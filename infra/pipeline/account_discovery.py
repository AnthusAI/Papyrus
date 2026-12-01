"""Run-time discovery for an account definition (epic PPY-0758a1, slice PPY-29a172).

A customer's account definition (`infra/account.yaml`) never holds a zone id, a CloudFront distribution id or a Cognito pool id: an id in Git is a
resource id in Git, and the product's list changes. The definition names the code that finds them, here, and the code only reads.

  route53.hostedZoneByName          {name: example.com}      the one public hosted zone of that name
  cloudfront.distributionsNotOwnedBy {prefix: acme-news}     every distribution in the account except the newsroom's own
  cognito.userPoolsNotOwnedBy        {prefix: acme-news}     every user pool in the account except the newsroom's own

"The newsroom's own" is a resource whose `aws:cloudformation:stack-name` tag starts with `<prefix>-`. A newsroom stack applied later (the edge
distribution, the Amplify backend's pool) is therefore never mistaken for the product's, and the execution policy's deny list keeps naming only the
product. Everything else in the account is the product's.

`cloud` is stack_deploy.AwsCli (or a fake with the same methods). Nothing here writes.
"""
from __future__ import annotations

STACK_NAME_TAG = "aws:cloudformation:stack-name"
NONE = "none"   # the execution policy's word for "the product has none of these"


class DiscoveryError(Exception):
    """A discovery could not give exactly the answer the definition needs. Nothing was read past it and nothing was changed."""


def owned_by(tags: dict[str, str], prefix: str) -> bool:
    return tags.get(STACK_NAME_TAG, "").startswith(prefix + "-")


def hosted_zone_by_name(cloud, name: str) -> str:
    zones = cloud.hosted_zones(name.rstrip(".") + ".")
    if len(zones) != 1:
        raise DiscoveryError(f"expected exactly one public hosted zone for {name}, found {len(zones)}")
    return zones[0]["Id"].removeprefix("/hostedzone/")


def distributions_not_owned_by(cloud, prefix: str) -> list[str]:
    found = []
    for item in cloud.cloudfront_distributions():
        if not owned_by(cloud.cloudfront_tags(item["ARN"]), prefix):
            found.append(item["Id"])
    return sorted(found) or [NONE]


def user_pools_not_owned_by(cloud, prefix: str) -> list[str]:
    found = []
    for pool in cloud.cognito_user_pools():
        if not owned_by(cloud.cognito_user_pool_tags(pool["Id"]), prefix):
            found.append(pool["Id"])
    return sorted(found) or [NONE]


DISCOVERIES = {
    "route53.hostedZoneByName": (hosted_zone_by_name, {"name"}),
    "cloudfront.distributionsNotOwnedBy": (distributions_not_owned_by, {"prefix"}),
    "cognito.userPoolsNotOwnedBy": (user_pools_not_owned_by, {"prefix"}),
}


def validate_spec(spec: dict) -> None:
    """The named discovery exists and has exactly its arguments. Offline."""
    name = spec.get("discover")
    if name not in DISCOVERIES:
        raise DiscoveryError(f"unknown discovery {name!r}; the ones that exist are {', '.join(sorted(DISCOVERIES))}")
    wanted = DISCOVERIES[name][1]
    given = set(spec) - {"discover"}
    if given != wanted:
        raise DiscoveryError(f"discovery {name} takes exactly {', '.join(sorted(wanted))}; got {', '.join(sorted(given)) or 'none'}")


def discover(cloud, spec: dict):
    """A string (one id) or a sorted list of ids, read from the account."""
    validate_spec(spec)
    function, arguments = DISCOVERIES[spec["discover"]]
    return function(cloud, **{key: spec[key] for key in arguments})
