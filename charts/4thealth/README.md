# 4tHealth Helm chart

Deploys 4tHealth to Kubernetes in one command. Built for GKE (Standard or Autopilot) and the
cluster that [gatecrest-labs/terraform-scripts](https://github.com/gatecrest-labs/terraform-scripts)
builds, and works on any cluster. It creates the same objects as that repository's Terraform
(`modules/app`), so use one or the other for this app, not both.

What it creates: a ConfigMap of settings, a data disk (PersistentVolumeClaim), one pod, a
ClusterIP Service, a NetworkPolicy and, if you turn it on, an Ingress. It does **not** create the
Secret: you make that yourself, so no password or key is ever in a values file or in Helm's
release history.

## Install

You need `kubectl` signed in to the cluster, Helm 3, and an image. Build and push the image with
`scripts/build-push.sh 4thealth <branch or tag> <registry>` from terraform-scripts; it prints the tag.

```bash
helm install 4thealth charts/4thealth --namespace 4thealth --create-namespace \
  --set image.repository=<registry>/4thealth --set image.tag=<tag> \
  --set env.FMG_PRIMARY_HOST=<FortiManager host name or address>
```

Then follow the notes Helm prints: create the secret (`SECRET_KEY` and `FMG_API_TOKEN`), and open the app with
`kubectl port-forward`.

## Settings

Every setting is in [values.yaml](values.yaml), with a comment. The ones you are most likely to
change:

| Setting | What it does |
|---|---|
| `image.repository`, `image.tag` | The image to run. Required. |
| `env.FMG_PRIMARY_HOST` | FortiManager host name or address. Required. |
| `persistence.storageClass` | Disk class. Use `gatecrest-retain` on the terraform-scripts platform. |
| `persistence.volumeName` | Reattach a disk kept from an earlier install or from Terraform. |
| `ingress.enabled`, `ingress.host` | Serve the app through Traefik on an internal host name. |
| `env` | Other non-secret settings, as name: value. |
| `secretFiles.infraTargets.enabled` | Read `infra_targets.json` from the `4thealth-files` secret. |

For anything longer than one line, put the settings in your own file and add `-f my-values.yaml`.
Keep that file out of version control if it holds host names you don't publish.

## Upgrade, check, remove

```bash
helm upgrade 4thealth charts/4thealth -n 4thealth --reuse-values --set image.tag=<new tag>
helm lint charts/4thealth --set image.repository=x --set image.tag=y --set env.FMG_PRIMARY_HOST=z
helm template 4thealth charts/4thealth --set image.repository=x --set image.tag=y --set env.FMG_PRIMARY_HOST=z   # see the objects
helm uninstall 4thealth -n 4thealth   # keeps the data disk; see the notes to delete it
```

**Cost:** a running pod and its disk are billed for as long as they exist, and the disk stays
after `helm uninstall` until you delete its claim. Check your provider's pricing.
