# Differential run: simnet against a real node

The same script ran on simnet and on `ghcr.io/raofoundation/subtensor-localnet:v602`, through the same bittensor SDK calls
(2026-12-23, `tools/differential.py`, run in CI on every push).

- Call outcomes that differ: **0 of 72**
- The node's last epoch (block 687) replayed through simnet: largest error 0.00002 (consensus 0.00002, incentive 0.00001, dividends 0.00001)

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
| miner without a permit sets weights | BadRequest | BadRequest |  |
| unregistered hotkey sets weights | refused by the SDK: not_registered | refused by the SDK: not_registered |  |
| validator 1 sets weights | ok | ok |  |
| validator 2 sets weights | ok | ok |  |
| commit with commit-reveal off | BadRequest | BadRequest |  |
| root: tempo for commit-reveal | ok | ok |  |
| owner enables commit-reveal | ok | ok |  |
| plain weights with commit-reveal on | BadRequest | BadRequest |  |
| reveal without a commit | NoWeightsCommitFound | NoWeightsCommitFound |  |
| commit a hash | ok | ok |  |
| reveal in the epoch of the commit | RevealTooEarly | RevealTooEarly |  |
| reveal with another salt | NoWeightsCommitFound | NoWeightsCommitFound |  |
| reveal in the next epoch | ok | ok |  |
| revealed weights are the committed ones | ok | ok |  |
| commit a hash again | ok | ok |  |
| reveal one epoch too late | RevealTooEarly | RevealTooEarly |  |
| set weights as a timelocked commit | ok | ok |  |
| an epoch is one tempo long | ok | ok |  |
| publish two text fields | ok | ok |  |
| they are stored as sent | ok | ok |  |
| publish a SHA-256 in their place | ok | ok |  |
| only the SHA-256 is stored | ok | ok |  |
| unregistered hotkey publishes | HotKeyNotRegisteredInSubNet | HotKeyNotRegisteredInSubNet |  |
| publish on a subnet that does not exist | SubnetNotExists | SubnetNotExists |  |
| publish a field only the chain may write | BadRequest | BadRequest |  |
| publish 1,536 bytes | ok | ok |  |
| they read back as text | ok | ok |  |
| publish 1,536 bytes again | ok | ok |  |
| publish past 3,100 bytes in one epoch | RateLimitExceeded | RateLimitExceeded |  |
| publish a timelocked field | ok | ok |  |
| it is stored sealed | ok | ok |  |

After the last epoch (stake differs by design: simnet stakes one TAO as one alpha, the node prices it
through the subnet's pool, so values may differ while the pattern should not):

| UID | who | permit (simnet / node) | incentive | dividends |
|---:|---|---|---|---|
| 0 | DiffOwner | True / True | 0.0000 / 0.0000 | 0.0000 / 0.0000 |
| 1 | DiffValidator1 | True / True | 0.0000 / 0.0000 | 0.7301 / 0.8771 |
| 2 | DiffValidator2 | True / True | 0.0000 / 0.0000 | 0.2699 / 0.1229 |
| 3 | DiffMiner1 | True / True | 0.6782 / 0.5175 | 0.0000 / 0.0000 |
| 4 | DiffMiner2 | True / True | 0.3218 / 0.3105 | 0.0000 / 0.0000 |
| 5 | DiffMiner3 | True / True | 0.0000 / 0.1720 | 0.0000 / 0.0000 |
