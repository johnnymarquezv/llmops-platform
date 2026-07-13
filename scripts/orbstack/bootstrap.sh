#!/usr/bin/env bash
set -Eeuo pipefail

KUBE_CONTEXT="${KUBE_CONTEXT:-orbstack}"
INGRESS_NGINX_CHART_VERSION="${INGRESS_NGINX_CHART_VERSION:-4.12.1}"

require_command() {
  if ! command -v "$1" >/dev/null 2>&1; then
    printf 'Required command not found: %s\n' "$1" >&2
    exit 1
  fi
}

for command_name in orb kubectl helm docker; do
  require_command "$command_name"
done

printf 'Starting OrbStack Kubernetes...\n'
orb start k8s

printf 'Waiting for the OrbStack node...\n'
kubectl --context "$KUBE_CONTEXT" wait \
  --for=condition=Ready \
  node \
  --all \
  --timeout=180s

if kubectl --context "$KUBE_CONTEXT" --namespace ingress-nginx \
  get deployment ingress-nginx-controller >/dev/null 2>&1 &&
  kubectl --context "$KUBE_CONTEXT" \
    get ingressclass nginx >/dev/null 2>&1; then
  printf 'Reusing the existing ingress-nginx controller.\n'
  kubectl --context "$KUBE_CONTEXT" --namespace ingress-nginx \
    rollout status deployment/ingress-nginx-controller --timeout=5m
else
  printf 'Installing ingress-nginx chart %s...\n' "$INGRESS_NGINX_CHART_VERSION"
  helm repo add ingress-nginx https://kubernetes.github.io/ingress-nginx \
    --force-update >/dev/null
  helm repo update ingress-nginx >/dev/null
  helm upgrade --install ingress-nginx ingress-nginx/ingress-nginx \
    --kube-context "$KUBE_CONTEXT" \
    --namespace ingress-nginx \
    --create-namespace \
    --version "$INGRESS_NGINX_CHART_VERSION" \
    --set controller.service.type=LoadBalancer \
    --set controller.watchIngressWithoutClass=false \
    --set controller.ingressClassResource.default=true \
    --wait \
    --timeout 5m
fi

printf 'OrbStack Kubernetes is ready (context: %s).\n' "$KUBE_CONTEXT"
kubectl --context "$KUBE_CONTEXT" get nodes -o wide
printf 'Ingress wildcard: *.k8s.orb.local\n'
