# Evidencia final · Daniel Carabalí · Kubernetes en Floci EKS e IaC

Despliegue del servicio en Kubernetes sobre Floci EKS (AWS emulado en local), prueba de persistencia de PostgreSQL y creación de la infraestructura desde cero con Terraform.
Todo se tomó el **9 de diciembre de 2026**: las capturas entre las 21:59 y las 22:12, y los `.txt` entre las 22:13 y las 22:16 (hora de Colombia), en el PC de Daniel, con `infra/evidencia-final.cmd` (commit `940a06c` de `main`).

## Resultado en una línea

La API corre con **2 réplicas `1/1 Running`** detrás de un Service; al **borrar el pod de PostgreSQL**, Kubernetes creó uno nuevo en 14 s y los datos siguieron intactos (**3 ejecuciones, 64 agregados y la fila marcada**); y Terraform **creó desde cero los 7 recursos** del clúster `voltrix-reportes-iac` (estado `ACTIVE`) y los **destruyó** al terminar.

## Archivos

| Archivo | Qué demuestra |
|---|---|
| `01-cluster-y-replicas.txt` | Nodo `Ready`. Deployment `api-reportes` **2/2**, `db-reportes` 1/1, los tres pods `1/1 Running`. El Service `api-reportes` tiene **dos endpoints** (`10.42.0.11:8000` y `10.42.0.8:8000`): reparte entre las 2 réplicas. |
| `02-api-por-service.txt` | Llamadas hechas dentro del clúster por el Service: `/health` → `disponible`, `baseDatos: ok`; `/reportes/generacion` devuelve agregados de PL-001. |
| `03-persistencia.txt` | **Antes:** pod `db-reportes-...n8rmh`, 3 filas en `ejecucion_calculo`, 64 en `agregado_generacion` y la fila `prueba-persistencia` (id 3). **Se borra el pod** a las 22:13:38. **Después:** pod nuevo `db-reportes-...qvq9m` (14 s de edad, otra IP) con **los mismos 3 y 64 y la misma fila id 3**. El PV y el PVC siguen `Bound`. La API se reconecta sola (`baseDatos: ok`). |
| `04-terraform-init-plan.txt` | Estado anterior apartado, `init`, `validate` (**Success**) y `plan`: **7 to add, 0 to change, 0 to destroy**. |
| `05-terraform-apply.txt` | `apply`: VPC, 2 subredes, 2 roles IAM, clúster EKS y grupo de nodos. **Apply complete! Resources: 7 added**. Outputs: `estado_cluster = "ACTIVE"`, endpoint `https://localhost:6501`. |
| `06-cluster-iac-creado.txt` | Floci lista los dos clústeres (`voltrix-reportes` y `voltrix-reportes-iac`); el nuevo está `ACTIVE` y su grupo de nodos `general` (t3.medium, 1 nodo) también. Su nodo k3s corre en el puerto 6501. |
| `07-terraform-destroy.txt` | **Destroy complete! Resources: 7 destroyed**. Se borra el volumen del nodo y solo queda el clúster del servicio. |
| `diagrama-despliegue.md` | Diagrama del despliegue en Floci EKS y en la EC2 (GitHub lo dibuja). |
| `captura-replicas.png` | Los tres pods `1/1 Running` y el Service `api-reportes` con sus 2 endpoints. |
| `captura-persistencia-antes.png` | Primera prueba, hecha a mano antes del script: pod `db-reportes-...shrnp` con 2 ejecuciones y 64 agregados (la fila marcada todavía no existía, por eso sale `0 rows`). |
| `captura-persistencia-borrado.png` | Se borra `...shrnp` y Kubernetes deja listo el pod nuevo `...n8rmh`. |
| `captura-persistencia-despues.png` | Pod nuevo `...n8rmh` (80 s de edad, 0 reinicios) con los mismos 2 y 64 registros. |
| `captura-terraform-apply.png` | Resultado del `apply` hecho a mano: se crean los roles, la VPC, las subredes, el clúster y el grupo de nodos. **Apply complete! Resources: 7 added**, con `estado_cluster = "ACTIVE"`. |
| `captura-cluster-iac.png` | Tras el `apply`, Floci lista `voltrix-reportes` y `voltrix-reportes-iac`, cada uno con su contenedor k3s. |
| `captura-terraform-destroy.png` | Resultado del `destroy`: se borran los 7 recursos en orden inverso. **Destroy complete! Resources: 7 destroyed**. |

**Por qué el volumen es estático.** Floci arranca k3s sin StorageClass, así que el PersistentVolume se define a mano (`hostPath` en el nodo, en `k8s/postgres.yaml`). Por eso los datos viven fuera del pod y sobreviven a su reinicio. En EKS real sería un volumen EBS.

**El clúster de Terraform es aparte.** `voltrix-reportes-iac` se crea solo para demostrar la IaC y se destruye al final; el servicio corre en `voltrix-reportes`, creado con `infra/floci/crear-cluster.cmd`. Así la prueba no toca el despliegue en uso.

## Comandos

Todo sale de un solo script, desde la raíz del repo en PowerShell:

```
.\infra\evidencia-final.cmd
```

Lo que hace, en orden:

```
# 01 · réplicas
kubectl get nodes -o wide
kubectl get deployments,pods,services -n voltrix-reportes -o wide
kubectl get endpoints api-reportes -n voltrix-reportes

# 02 · la API por el Service, desde dentro del clúster
kubectl exec -n voltrix-reportes deploy/api-reportes -- python -c "...urlopen('http://api-reportes/health')..."

# 03 · persistencia (consultas en infra/sql/)
kubectl exec -i -n voltrix-reportes deploy/db-reportes -- sh -c "psql ... -f -" < sql\persistencia-marca.sql
kubectl exec -i -n voltrix-reportes deploy/db-reportes -- sh -c "psql ... -f -" < sql\persistencia-consulta.sql
kubectl delete pod -l app=db-reportes -n voltrix-reportes
kubectl wait --for=condition=ready pod -l app=db-reportes -n voltrix-reportes --timeout=180s
kubectl exec -i -n voltrix-reportes deploy/db-reportes -- sh -c "psql ... -f -" < sql\persistencia-consulta.sql

# 04 a 07 · Terraform desde cero (el estado anterior se aparta como terraform.tfstate.anterior)
terraform -chdir=terraform\floci-eks init
terraform -chdir=terraform\floci-eks validate
terraform -chdir=terraform\floci-eks plan
terraform -chdir=terraform\floci-eks apply -auto-approve
aws eks describe-cluster --name voltrix-reportes-iac --profile floci
terraform -chdir=terraform\floci-eks destroy -auto-approve
docker volume rm floci-aws-eks-voltrix-reportes-iac
```
