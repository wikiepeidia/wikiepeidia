"""Calculate overview fields for the public repositories in the Metrics inventory."""

import json
import os
import sys
from collections import Counter
from pathlib import Path

_SCRIPTS = str(Path(__file__).resolve().parents[1])
if _SCRIPTS not in sys.path:
    sys.path.insert(0, _SCRIPTS)

from metrics.github import gh  # noqa: E402


def compute_stats(pages):
    if isinstance(pages, dict):
        pages = [pages]
    if not isinstance(pages, list) or not pages:
        raise RuntimeError("GraphQL repository query returned no pages.")
    repos = []
    for page in pages:
        user = (page.get("data") or {}).get("user") if isinstance(page, dict) else None
        repositories = user.get("repositories") if isinstance(user, dict) else None
        nodes = repositories.get("nodes") if isinstance(repositories, dict) else None
        if not isinstance(nodes, list):
            raise RuntimeError("GraphQL repository query returned missing user or repositories data.")
        repos.extend(repo for repo in nodes if isinstance(repo, dict))
    licenses = Counter((repo.get("licenseInfo") or {}).get("spdxId") for repo in repos)
    for unknown in (None, "", "Other", "NOASSERTION", "NONE"):
        licenses.pop(unknown, None)
    favorite = min(licenses, key=lambda name: (-licenses[name], name)) if licenses else None
    return {"releases": sum((repo.get("releases") or {}).get("totalCount") or 0 for repo in repos),
            "deployments": sum((repo.get("deployments") or {}).get("totalCount") or 0 for repo in repos),
            "license": favorite}


def main():
    owner = os.environ["GITHUB_REPOSITORY_OWNER"]
    query = """query($login:String!,$endCursor:String) { user(login:$login) {
      repositories(first:100,after:$endCursor,privacy:PUBLIC,ownerAffiliations:[OWNER,COLLABORATOR,ORGANIZATION_MEMBER]){
        pageInfo{hasNextPage endCursor}
        nodes{releases{totalCount} deployments{totalCount} licenseInfo{spdxId}}
      }
    } }"""
    pages = gh("graphql", "--paginate", "--slurp", "-f", f"query={query}", "-f", f"login={owner}")
    stats = compute_stats(pages)
    with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf8") as output:
        print("stats=" + json.dumps(stats), file=output)


if __name__ == "__main__":
    main()
