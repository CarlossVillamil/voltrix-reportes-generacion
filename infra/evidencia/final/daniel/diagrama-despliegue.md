# Diagrama del despliegue · Equipo 4 · Reportes de Generación

GitHub dibuja los diagramas de abajo directamente en esta página.

## 1. Kubernetes en Floci EKS

```mermaid
flowchart TB
    subgraph PC["PC del equipo · Windows + Docker Desktop"]
        TF["Terraform<br/>infra/terraform/floci-eks"]
        CLI["AWS CLI y kubectl"]
        IMG["cargar-imagen.cmd<br/>docker build + ctr import"]

        subgraph FLOCI["Contenedor floci · AWS emulado · puerto 4566"]
            AWSAPI["EKS · IAM · EC2 · VPC"]
        end

        subgraph NODO["Contenedor k3s · nodo del clúster voltrix-reportes · API en 6500"]
            subgraph NS["Namespace voltrix-reportes"]
                SVCAPI["Service api-reportes<br/>ClusterIP · puerto 80"]
                API1["Pod api-reportes 1<br/>puerto 8000 · límite 448 MiB"]
                API2["Pod api-reportes 2<br/>puerto 8000 · límite 448 MiB"]
                SVCDB["Service db-reportes<br/>ClusterIP · puerto 5432 · solo interno"]
                DB["Pod db-reportes<br/>PostgreSQL 16 · límite 256 MiB"]
                PVC["PVC db-reportes-datos · 1 GiB"]
                PV["PV hostPath en el nodo<br/>/var/lib/voltrix/db-reportes"]
                CM["ConfigMap api-reportes-config<br/>URLs de los Equipos 1 y 2"]
                SEC["Secret db-reportes-credenciales<br/>usuario y clave de la base"]
            end
        end
    end

    E1["Equipo 1 · Inventario de Activos<br/>GET /plantas · GET /activos/id"]
    E2["Equipo 2 · Telemetría de Plantas<br/>GET /telemetria/plantaId"]

    TF -->|"crea VPC, roles, clúster y nodos"| AWSAPI
    CLI -->|"aws eks"| AWSAPI
    AWSAPI -->|"arranca el nodo"| NODO
    CLI -->|"kubectl"| NS
    IMG -->|"imagen de la API"| NODO

    SVCAPI --> API1
    SVCAPI --> API2
    API1 --> SVCDB
    API2 --> SVCDB
    SVCDB --> DB
    DB --> PVC
    PVC --> PV

    CM -.->|"envFrom"| API1
    CM -.->|"envFrom"| API2
    SEC -.->|"envFrom"| API1
    SEC -.->|"envFrom"| API2
    SEC -.->|"usuario y clave"| DB

    API1 -->|"HTTP · X-Equipo-Consumidor: equipo-4"| E1
    API1 --> E2
    API2 --> E1
    API2 --> E2
```

| Pieza | Para qué |
| --- | --- |
| **2 réplicas + Service** | El Service reparte las peticiones entre los dos pods. Si uno falla, el otro sigue atendiendo |
| **Probes** | Startup y readiness sobre `/health`: si la base no responde, el pod sale del balanceo. Liveness por TCP: Kubernetes reinicia el pod solo si el proceso se cuelga |
| **PVC + PV** | Los datos de PostgreSQL viven en el disco del nodo, fuera del pod. Si el pod se borra, el nuevo encuentra los mismos datos |
| **ConfigMap y Secret** | La configuración y las credenciales van separadas de la imagen. El Secret real no se sube al repositorio |
| **Floci** | Emula AWS en el PC. En EKS real, la imagen se subiría a ECR y el disco sería un volumen EBS |

## 2. Producción en EC2

```mermaid
flowchart LR
    TF2["Terraform<br/>infra/terraform/ec2"]
    OTROS["Equipos 5, 6 y 7"]

    subgraph AWS["AWS us-east-2"]
        SG["Security Group<br/>22 solo IPs del equipo · 8080 abierto"]
        subgraph EC2["EC2 t3.micro · Ubuntu 26.04 · 1 GiB RAM + 1 GiB swap"]
            subgraph DC["docker compose · red voltrix-reportes-net"]
                APIEC2["api-reportes<br/>8080 a 8000 · límite 448 MiB"]
                DBEC2["db-reportes<br/>PostgreSQL 16 · sin puertos publicados"]
            end
        end
    end

    TF2 -->|"apply: instancia, SG y user_data"| EC2
    OTROS -->|"GET /reportes/generacion"| SG
    SG --> APIEC2
    APIEC2 --> DBEC2
```

El `user_data` deja la instancia lista sin entrar a la máquina: swap, Docker, el repositorio, el `.env` con una clave aleatoria y `docker compose up`.
