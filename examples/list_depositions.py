"""List depositions for the account in the current OneDep configuration."""

from argparse import ArgumentParser

from onedep_lib import TokenStore
from onedep_lib.apis.deposit.client import HttpApiClient
from onedep_lib.config import DepositConfig


def main() -> None:
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--expected-count", type=int, help="Fail if the number of depositions differs.")
    args = parser.parse_args()

    config = DepositConfig.load()
    client = HttpApiClient(config, auth_provider=TokenStore(config))
    depositions = client.get_all_depositions()
    for deposition in depositions:
        print(deposition.dep_id)

    count = len(depositions)
    print(f"Fetched {count} depositions.")
    if args.expected_count is not None and count != args.expected_count:
        raise SystemExit(f"Expected {args.expected_count} depositions, got {count}.")


if __name__ == "__main__":
    main()
