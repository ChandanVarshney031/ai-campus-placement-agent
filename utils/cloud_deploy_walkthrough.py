"""Cloud-deployment walkthrough steps for AWS, GCP, and Azure."""
from __future__ import annotations

from typing import Dict, List


CLOUD_STEPS: Dict[str, List[str]] = {
    "aws": ["Build container image", "Push to ECR", "Create ECS/App Runner service", "Configure ALB & TLS"],
    "gcp": ["Build container image", "Push to Artifact Registry", "Deploy to Cloud Run", "Bind custom domain"],
    "azure": ["Build container image", "Push to ACR", "Deploy to Azure Container Apps", "Configure ingress"],
}


def get_deploy_walkthrough(provider: str = "gcp") -> Dict[str, object]:
    key = provider.strip().lower()
    return {"provider": key, "steps": list(CLOUD_STEPS.get(key, CLOUD_STEPS["gcp"]))}
