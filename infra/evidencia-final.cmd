@echo off
rem Evidencia final de Daniel en infra\evidencia\final\daniel (un .txt por prueba)
rem Requiere: Floci arriba y el servicio desplegado (k8s\desplegar.cmd)
setlocal EnableExtensions EnableDelayedExpansion
cd /d "%~dp0"
set "OUT=evidencia\final\daniel"
set "NS=voltrix-reportes"
set "TF=terraform\floci-eks"
if not exist "%OUT%" mkdir "%OUT%"

rem Trabajar sobre el cluster del servicio y validar que responde
kubectl config use-context floci-voltrix-reportes >nul
kubectl get nodes >nul 2>&1
if errorlevel 1 (
  echo El cluster no responde. Revisa Floci y el nodo antes de seguir.
  exit /b 1
)

echo [1/7] Cluster y 2 replicas
(
  echo Fecha: %date% %time%
  echo.
  echo ^> kubectl get nodes -o wide
  kubectl get nodes -o wide
  echo.
  echo ^> kubectl get deployments,pods,services -n %NS% -o wide
  kubectl get deployments,pods,services -n %NS% -o wide
  echo.
  echo ^> kubectl get endpoints api-reportes -n %NS%
  kubectl get endpoints api-reportes -n %NS%
) > "%OUT%\01-cluster-y-replicas.txt" 2>&1

rem Llamadas desde dentro del cluster, por el Service
echo [2/7] La API responde por el Service
(
  echo Fecha: %date% %time%
  echo.
  echo ^> GET http://api-reportes/health
  kubectl exec -n %NS% deploy/api-reportes -- python -c "import urllib.request as u; print(u.urlopen('http://api-reportes/health').read().decode())"
  echo.
  echo ^> GET http://api-reportes/reportes/generacion?plantaId=PL-001^&limit=2  [X-Equipo-Consumidor: equipo-5]
  kubectl exec -n %NS% deploy/api-reportes -- python -c "import urllib.request as u; r=u.Request('http://api-reportes/reportes/generacion?plantaId=PL-001&limit=2', headers={'X-Equipo-Consumidor': 'equipo-5'}); print(u.urlopen(r).read().decode())"
) > "%OUT%\02-api-por-service.txt" 2>&1

rem Persistencia: marcar, borrar el pod de PostgreSQL y comprobar que los datos siguen
echo [3/7] Persistencia: se borra el pod de PostgreSQL
(
  echo Fecha: %date% %time%
  echo.
  echo === ANTES ===
  echo ^> kubectl get pods -l app=db-reportes -n %NS% -o wide
  kubectl get pods -l app=db-reportes -n %NS% -o wide
  echo.
  echo ^> psql: fila marcada 'prueba-persistencia'
  kubectl exec -i -n %NS% deploy/db-reportes -- sh -c "psql -q -U $POSTGRES_USER -d reportes -f -" < sql\persistencia-marca.sql
  echo ^> psql: conteo
  kubectl exec -i -n %NS% deploy/db-reportes -- sh -c "psql -U $POSTGRES_USER -d reportes -f -" < sql\persistencia-consulta.sql
  echo.
  echo === BORRAR EL POD: !time! ===
  echo ^> kubectl delete pod -l app=db-reportes -n %NS%
  kubectl delete pod -l app=db-reportes -n %NS%
  echo.
  echo ^> kubectl wait --for=condition=ready pod -l app=db-reportes -n %NS% --timeout=180s
  kubectl wait --for=condition=ready pod -l app=db-reportes -n %NS% --timeout=180s
  echo.
  echo === DESPUES: !time! ===
  echo ^> kubectl get pods -l app=db-reportes -n %NS% -o wide
  kubectl get pods -l app=db-reportes -n %NS% -o wide
  echo.
  echo ^> psql: conteo
  kubectl exec -i -n %NS% deploy/db-reportes -- sh -c "psql -U $POSTGRES_USER -d reportes -f -" < sql\persistencia-consulta.sql
  echo.
  echo ^> kubectl get pv,pvc -n %NS%
  kubectl get pv,pvc -n %NS%
) > "%OUT%\03-persistencia.txt" 2>&1

rem La API se reconecta sola a la base nueva
timeout /t 10 /nobreak >nul
(
  echo.
  echo ^> GET http://api-reportes/health  [despues del reinicio de la base]
  kubectl exec -n %NS% deploy/api-reportes -- python -c "import urllib.request as u; print(u.urlopen('http://api-reportes/health').read().decode())"
) >> "%OUT%\03-persistencia.txt" 2>&1

rem Terraform desde cero: se aparta el estado viejo para que todo se cree de nuevo
echo [4/7] Terraform init y plan desde cero
if exist "%TF%\terraform.tfstate" move /y "%TF%\terraform.tfstate" "%TF%\terraform.tfstate.anterior" >nul
if exist "%TF%\terraform.tfstate.backup" move /y "%TF%\terraform.tfstate.backup" "%TF%\terraform.tfstate.backup.anterior" >nul
(
  echo Fecha: %date% %time%
  echo.
  echo ^> terraform -chdir=%TF% init
  terraform -chdir=%TF% init -input=false -no-color
  echo.
  echo ^> terraform -chdir=%TF% validate
  terraform -chdir=%TF% validate -no-color
  echo.
  echo ^> terraform -chdir=%TF% plan
  terraform -chdir=%TF% plan -input=false -no-color
) > "%OUT%\04-terraform-init-plan.txt" 2>&1

echo [5/7] Terraform apply, tarda un par de minutos
(
  echo Fecha: %date% %time%
  echo.
  echo ^> terraform -chdir=%TF% apply -auto-approve
  terraform -chdir=%TF% apply -auto-approve -input=false -no-color
  echo.
  echo ^> terraform -chdir=%TF% output
  terraform -chdir=%TF% output -no-color
  echo.
  echo Fin: !time!
) > "%OUT%\05-terraform-apply.txt" 2>&1

echo [6/7] Cluster creado por Terraform
(
  echo Fecha: %date% %time%
  echo.
  echo ^> aws eks list-clusters --profile floci
  aws eks list-clusters --profile floci
  echo.
  echo ^> aws eks describe-cluster --name voltrix-reportes-iac --profile floci
  aws eks describe-cluster --name voltrix-reportes-iac --query "cluster.{Nombre:name,Estado:status,Endpoint:endpoint,Rol:roleArn}" --output table --profile floci
  echo.
  echo ^> aws eks describe-nodegroup --cluster-name voltrix-reportes-iac --nodegroup-name general --profile floci
  aws eks describe-nodegroup --cluster-name voltrix-reportes-iac --nodegroup-name general --query "nodegroup.{Grupo:nodegroupName,Estado:status,Tipo:instanceTypes[0],Deseados:scalingConfig.desiredSize}" --output table --profile floci
  echo.
  echo ^> docker ps --filter name=floci-aws-eks
  docker ps --filter "name=floci-aws-eks" --format "table {{.Names}}\t{{.Status}}\t{{.Ports}}"
) > "%OUT%\06-cluster-iac-creado.txt" 2>&1

rem Destroy: libera memoria y borra el volumen del nodo para no heredar su IP
echo [7/7] Terraform destroy
(
  echo Fecha: %date% %time%
  echo.
  echo ^> terraform -chdir=%TF% destroy -auto-approve
  terraform -chdir=%TF% destroy -auto-approve -input=false -no-color
  echo.
  echo ^> docker volume rm floci-aws-eks-voltrix-reportes-iac
  docker rm -f -v floci-aws-eks-voltrix-reportes-iac
  docker volume rm floci-aws-eks-voltrix-reportes-iac
  echo.
  echo ^> aws eks list-clusters --profile floci
  aws eks list-clusters --profile floci
) > "%OUT%\07-terraform-destroy.txt" 2>&1

echo.
echo Listo. Evidencia en %~dp0%OUT%
dir /b "%OUT%"
endlocal
