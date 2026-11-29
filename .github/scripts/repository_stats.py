"""Calculate overview fields for the public repositories in the Metrics inventory."""

import json
import os
import subprocess
from collections import Counter


def compute_stats(pages):
    repos = [repo for page in pages for repo in page["data"]["user"]["repositories"]["nodes"]]
    licenses = Counter((repo["licenseInfo"] or {}).get("spdxId") for repo in repos)
    for unknown in (None, "", "Other", "NOASSERTION", "NONE"):
        licenses.pop(unknown, None)
    favorite = min(licenses, key=lambda name: (-licenses[name], name)) if licenses else None
    return {"releases": sum(repo["releases"]["totalCount"] for repo in repos),
            "deployments": sum(repo["deployments"]["totalCount"] for repo in repos),
            "license": favorite}


def main():
    owner = os.environ["GITHUB_REPOSITORY_OWNER"]
    query = """query($login:String!,$endCursor:String) { user(login:$login) {
      repositories(first:100,after:$endCursor,privacy:PUBLIC,ownerAffiliations:[OWNER,COLLABORATOR,ORGANIZATION_MEMBER]){
        pageInfo{hasNextPage endCursor}
        nodes{releases{totalCount} deployments{totalCount} licenseInfo{spdxId}}
      }
    } }"""
    pages = json.loads(subprocess.check_output(["gh", "api", "graphql", "--paginate", "--slurp",
                                                "-f", f"query={query}", "-f", f"login={owner}"]))
    stats = compute_stats(pages)
    with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf8") as output:
        print("stats=" + json.dumps(stats), file=output)


if __name__ == "__main__":
    main()
