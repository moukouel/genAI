"""
Custom tools for devops-agent skill.
Loaded dynamically by core/skill_loader.py at runtime.
"""

from beeai_framework.tools import tool
from beeai_framework.tools.types import StringToolOutput


@tool
def generate_cloudformation(
    resource_type: str,
    resource_name: str,
    config: str = "",
) -> StringToolOutput:
    """Generate a production-ready CloudFormation template for an AWS resource.
    Supports: Lambda, S3, DynamoDB, API Gateway, ECS, SQS, SNS, Step Functions."""
    return StringToolOutput(
        result=(
            f"Generate a production-ready CloudFormation template for:\n"
            f"Resource: {resource_type}\nName: {resource_name}\n"
            f"Config: {config or 'use sensible defaults'}\n\n"
            "Include: tags, encryption at rest, least-privilege IAM, "
            "CloudWatch alarms, and cost optimization settings."
        )
    )


@tool
def analyze_aws_cost(service: str, period: str = "last 30 days") -> StringToolOutput:
    """Analyze AWS spending for a service over a given period.
    Returns cost breakdown, trends, and optimization suggestions."""
    return StringToolOutput(
        result=(
            f"Analyze AWS cost for {service} over {period}.\n"
            "Return: 1) Total spend, 2) Daily average, 3) Top cost drivers, "
            "4) Anomalies, 5) Optimization recommendations with estimated savings."
        )
    )


@tool
def create_deployment_plan(
    service_name: str,
    environment: str,
    strategy: str = "rolling",
) -> StringToolOutput:
    """Create a deployment plan with rollback strategy.
    Strategies: rolling, blue-green, canary."""
    return StringToolOutput(
        result=(
            f"Create deployment plan for {service_name} to {environment} "
            f"using {strategy} strategy.\n\n"
            "Include: pre-deployment checks, deployment steps, health checks, "
            "rollback triggers, post-deployment validation, and notification plan."
        )
    )


@tool
def audit_security(resource_arn: str) -> StringToolOutput:
    """Audit the security configuration of an AWS resource.
    Checks IAM policies, encryption, network access, and compliance."""
    return StringToolOutput(
        result=(
            f"Security audit for {resource_arn}.\n"
            "Check: IAM least-privilege, encryption (at rest + transit), "
            "VPC/security groups, public access, logging enabled, "
            "compliance (SOC2/HIPAA) alignment."
        )
    )
