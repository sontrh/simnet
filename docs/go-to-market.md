# Who it is for, and how it reaches them

**The problem.** Bittensor 11 removed `MockSubtensor`. A team that wants to test its validator has to run a node, wait for a testnet block every 12 seconds, or write its own fake chain.

**Who has it.** On 22 December 2026 the public code of 32 mainnet subnets pinned bittensor 11, and [24 of them had written their own fake](stand-ins.md). They are the first users. The second group is the teams still to move: of 15 well-known subnet repositories read on 28 November, 13 pinned bittensor 9 or 10, and the old mock is gone when they upgrade.

**Why they would switch.** simnet does what those fakes do and also computes the epoch, checked against [107 mainnet epochs](replay.md) and [a real node](differential.md). It is one `pip install`, two pytest fixtures and no change to the code under test. The [page](https://sontrh.github.io/simnet/try/) shows it before anything is installed.

**How it reaches them.**

1. Run a team's own published code on simnet first, then show them the test. Done for subnets 42, 78 and 142, with an invitation on each repository. No team has adopted it yet.
2. Offer simnet to the SDK's maintainers as an option in the migration guide, which today says to test against a local node.
3. Subnet builders in this hackathon and the next: the robustness report answers the question their judges ask.

**What it costs.** simnet is free, under Apache-2.0. It runs on the user's machine and in their CI, and the page is static, so there are no servers to pay for. The cost is following the SDK: a nightly job tests each new release.

**What could pay for it.** Reviews of an incentive mechanism before launch, with the team's own validator code as the policy under attack. That is a plan, not a service on offer today.

**Next.** Stake pool pricing, child keys, and a GitHub Action that posts the robustness report on a pull request.
