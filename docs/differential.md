# Differential run: simnet against a real node

The same script ran on simnet and on `ghcr.io/raofoundation/subtensor-localnet:v497`, through the same bittensor SDK calls
(2026-12-22, `tools/differential.py`, run in CI on every push).

- Call outcomes that differ: **0 of 45**
- The node's last epoch (block 327) replayed through simnet: largest error 0.00002 (consensus 0.00002, incentive 0.00002, dividends 0.00001)

| step | simnet | node | |
|---|---|---|---|
| fund DiffOwner | ok | ok |  |
| fund DiffOutsider | ok | ok |  |
| fund DiffValidator1 | ok | ok |  |
| fund DiffValidator2 | ok | ok |  |
| fund DiffMiner1 | ok | ok |  |
| fund DiffMiner2 | ok | ok |  |
| fund DiffMiner3 | ok | ok |  |
| outsider calls sudo | BadSigner | BadSigner |  |
| root: start call delay | ok | ok |  |
| root: sudo_set_network_rate_limit 0 | ok | ok |  |
| root: sudo_set_tx_rate_limit 0 | ok | ok |  |
| root: sudo_set_owner_hparam_rate_limit 0 | ok | ok |  |
| root: sudo_set_admin_freeze_window 0 | ok | ok |  |
| start call on a subnet that does not exist | SubnetNotExists | SubnetNotExists |  |
| register subnet | ok | ok |  |
| start call too early | StartCallNotReady | StartCallNotReady |  |
| start call by a non-owner | BadOrigin | BadOrigin |  |
| stake before the subnet starts | SubtokenDisabled | SubtokenDisabled |  |
| register below the current price | RegistrationPriceLimitExceeded | RegistrationPriceLimitExceeded |  |
| register DiffValidator1 | ok | ok |  |
| register DiffValidator2 | ok | ok |  |
| register DiffMiner1 | ok | ok |  |
| register DiffMiner2 | ok | ok |  |
| register DiffMiner3 | ok | ok |  |
| register the same hotkey again | HotKeyAlreadyRegisteredInSubNet | HotKeyAlreadyRegisteredInSubNet |  |
| set weights right after registering | refused by the SDK: rate_limited | refused by the SDK: rate_limited |  |
| owner sets tempo below MinTempo | TempoOutOfBounds | TempoOutOfBounds |  |
| outsider sets immunity period | BadOrigin | BadOrigin |  |
| owner disables commit-reveal | ok | ok |  |
| owner sets weights rate limit (root only) | BadOrigin | BadOrigin |  |
| root: tempo | ok | ok |  |
| root: weights rate limit 0 | ok | ok |  |
| start call | ok | ok |  |
| start call again | FirstEmissionBlockNumberAlreadySet | FirstEmissionBlockNumberAlreadySet |  |
| stake 500 TAO on DiffValidator1 | ok | ok |  |
| stake 200 TAO on DiffValidator2 | ok | ok |  |
| stake on a hotkey that does not exist | HotKeyAccountNotExists | HotKeyAccountNotExists |  |
| serve axon DiffMiner1 | ok | ok |  |
| serve axon DiffMiner2 | ok | ok |  |
| serve axon DiffMiner3 | ok | ok |  |
| serve axon again at once | ServingRateLimitExceeded | ServingRateLimitExceeded |  |
| miner without a permit sets weights | NeuronNoValidatorPermit | NeuronNoValidatorPermit |  |
| unregistered hotkey sets weights | refused by the SDK: not_registered | refused by the SDK: not_registered |  |
| validator 1 sets weights | ok | ok |  |
| validator 2 sets weights | ok | ok |  |

After the last epoch (stake differs by design: simnet stakes one TAO as one alpha, the node prices it
through the subnet's pool, so values may differ while the pattern should not):

| UID | who | permit (simnet / node) | incentive | dividends |
|---:|---|---|---|---|
| 0 | DiffOwner | True / True | 0.0000 / 0.0000 | 0.0000 / 0.0000 |
| 1 | DiffValidator1 | True / True | 0.0000 / 0.0000 | 0.7736 / 0.8579 |
| 2 | DiffValidator2 | True / True | 0.0000 / 0.0000 | 0.2264 / 0.1421 |
| 3 | DiffMiner1 | True / True | 0.5302 / 0.5196 | 0.0000 / 0.0000 |
| 4 | DiffMiner2 | True / True | 0.3181 / 0.3118 | 0.0000 / 0.0000 |
| 5 | DiffMiner3 | True / True | 0.1518 / 0.1686 | 0.0000 / 0.0000 |
