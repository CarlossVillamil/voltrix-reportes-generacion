# k8s/ · Despliegue en Floci EKS (Equipo 4)

| Archivo | Contenido |
| --- | --- |
| `namespace.yaml` | Namespace `voltrix-reportes` |
| `configmap.yaml` | Configuración de la API (`MODO_SIMULADO`, `MAX_WORKERS`, `DB_POOL_SIZE`, URLs de los Equipos 1 y 2) |
| `secret.example.yaml` | Plantilla de credenciales. El real (`secret.yaml`) no se sube |
| `postgres.yaml` | PersistentVolume + PVC de 1 GiB, Deployment de PostgreSQL (1 réplica, 256 MiB) y Service interno |
| `api.yaml` | Deployment de la API (2 réplicas, 448 MiB, probes) y Service |
| `desplegar.cmd` | Aplica todo en orden y carga los datos de ejemplo |

## Desplegar

Requiere el clúster de `infra/floci` creado.

```
copy k8s\secret.example.yaml k8s\secret.yaml      (cambiar la clave en las dos líneas)
infra\floci\cargar-imagen.cmd
k8s\desplegar.cmd
```

## Probar

```
kubectl port-forward -n voltrix-reportes svc/api-reportes 8080:80
curl.exe http://localhost:8080/health
```

## Decisiones

- **Imagen:** el ECR de Floci no es alcanzable desde el Docker de Windows, así que `cargar-imagen.cmd` la importa directo al nodo y el Deployment usa `imagePullPolicy: Never`. En EKS real se subiría a ECR.
- **Volumen:** Floci arranca k3s sin StorageClass, así que el PersistentVolume se define a mano (`hostPath` en el nodo). En EKS real sería un volumen EBS gp3.
- **Probes de la API:** startup y readiness sobre `/health` (si la base cae, el pod sale del balanceo); liveness por TCP, para no reiniciar las réplicas cuando el problema es la base.
- **Conexiones:** `DB_POOL_SIZE=5` × 2 réplicas = 10, por debajo de `max_connections=20`.

## Guía para el equipo

El clúster de Floci corre en el PC de cada uno. Actualizar el tuyo no actualiza el de otro integrante.

### Montar el clúster (solo la primera vez)

Requisitos: Docker Desktop abierto (*Engine running*), AWS CLI v2 y kubectl (`winget install Amazon.AWSCLI` y `winget install Kubernetes.kubectl`). Desde la raíz del repo, en PowerShell:

```
git pull origin main
docker compose -f infra\floci\docker-compose.yml up -d
.\infra\floci\crear-cluster.cmd
copy k8s\secret.example.yaml k8s\secret.yaml
```

Cambiar la clave en `k8s\secret.yaml` (la misma en `DB_PASSWORD` y en `DATABASE_URL`) y luego:

```
.\infra\floci\cargar-imagen.cmd
.\k8s\desplegar.cmd
```

### Actualizar la API cuando cambie el código

```
docker compose -f infra\floci\docker-compose.yml up -d
git pull origin main
.\infra\floci\cargar-imagen.cmd; kubectl rollout restart deployment/api-reportes -n voltrix-reportes; kubectl rollout status deployment/api-reportes -n voltrix-reportes
```

Si cambió `k8s/configmap.yaml` (URLs o variables nuevas), aplicarlo antes del `rollout restart`:

```
kubectl apply -f k8s\configmap.yaml
```

### Probar el consumo real de los Equipos 1 y 2

```
kubectl exec -n voltrix-reportes deploy/api-reportes -- python -c "import json,urllib.request as u; b=json.dumps({'plantaIds':['PL-001'],'desde':'2026-11-18T00:00:00-05:00','hasta':'2026-11-25T00:00:00-05:00'}).encode(); r=u.Request('http://api-reportes/reportes/generar', data=b, headers={'Content-Type':'application/json','X-Equipo-Consumidor':'equipo-5'}); print(u.urlopen(r, timeout=120).read().decode())"
```

Debe responder con `"generados"` mayor que 0.

### Si algo falla

| Síntoma | Qué hacer |
| --- | --- |
| `Connection was closed` al usar `aws` | Floci está arrancando: esperar un minuto |
| kubectl: `connectex: No connection could be made` | Revisar el nodo: `docker ps -a --filter "name=floci-aws-eks"` |
| El nodo se apaga solo (`Exited (1)`) y su log dice `failed to find interface with specified node ip` | Docker le cambió la IP al nodo. Recrear: `.\infra\floci\eliminar-cluster.cmd`, `docker rm -f -v floci-aws-eks-voltrix-reportes`, `docker volume rm floci-aws-eks-voltrix-reportes`, `.\infra\floci\crear-cluster.cmd`, `.\infra\floci\cargar-imagen.cmd` y `.\k8s\desplegar.cmd` |
| Pods en `ErrImageNeverPull` | Falta cargar la imagen: `.\infra\floci\cargar-imagen.cmd` |
| Pods en `CrashLoopBackOff` | `kubectl logs -n voltrix-reportes deploy/api-reportes` |
| Pod de la base en `Pending` | `kubectl describe pod -n voltrix-reportes -l app=db-reportes` |

## Borrar

```
kubectl delete namespace voltrix-reportes
kubectl delete pv db-reportes-datos-pv
```
