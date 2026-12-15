# OrbitSplit — atomic revenue splits on Stellar

**One transaction pays the whole team.** OrbitSplit splits a payment between
contributors (creator / editor / platform, a DAO working group, an AI-agent
crew) as a single multi-operation Stellar transaction: either every leg
settles or none of them does, so nobody ends up half-paid and there is no
"did the second transfer go through?" reconciliation.

Built for **Stellar Hacks: Full Orbit** (DoraHacks). It runs on Stellar
**testnet** with free Friendbot XLM — no mainnet funds are needed to try it.

## Who it is for

- Creator teams splitting sponsorship / subscription revenue by fixed shares.
- Agent-payment setups (x402 / MPP style) where one job pays several agents.
- Any small group that currently sends N separate transfers and reconciles by hand.

## How it works

1. Shares are given in basis points and must sum to 10,000.
2. The total is split exact to the stroop (1 XLM = 10^7 stroops); rounding
   dust goes to the first share so the legs always sum exactly to the total.
3. All legs go into **one** Stellar transaction with a hash memo
   `sha256("orbitsplit:<invoice-id>")`, binding the on-chain payment to the
   off-chain invoice without leaking invoice contents.
4. After submission the tool re-reads every recipient balance from Horizon
   and verifies each delta matches the intended leg before printing a receipt.

## How to run

Zero dependencies — stock Python 3.10+ is enough (the Ed25519 signing and
XDR encoding live in `stellar_min.py`, so there is nothing to pip-install):

```bash
python3 orbit_split.py --receipt receipt.json
```

That one command creates throwaway testnet accounts, funds them from
Friendbot, executes a 25 XLM split (creator 60% / editor 25% / platform 15%),
verifies the balances on Horizon, and prints the transaction hash + explorer
link. Demo keys are generated in memory and never written to disk.

Custom split:

```bash
python3 orbit_split.py --total 100 --invoice inv-2026-001 \
  --shares "alice:5000,bob:3000,carol:2000"
```

Offline unit tests (no network):

```bash
python3 -m unittest -v
```

## Verified on Stellar testnet

A real demo run settled on Stellar testnet (ledger 6257798):

- Transaction: [`755b91d3eaafcd00c18a9a73e7db7de730069ca7b51849a98b69d27b437b7263`](https://stellar.expert/explorer/testnet/tx/755b91d3eaafcd00c18a9a73e7db7de730069ca7b51849a98b69d27b437b7263)
- 25 XLM split in one transaction: creator +15, editor +6.25, platform +3.75,
  each balance delta verified back from Horizon.
- Full machine-readable receipt: [`demo-receipt.json`](demo-receipt.json)

## Honest status

- ✅ Working: exact stroop-level splitting, single-transaction multi-payment,
  invoice memo hash, Horizon balance verification, JSON receipt, unit tests.
- 🚧 Not yet: mainnet mode with user-supplied keys / Freighter signing,
  non-native assets (USDC trustlines), recurring schedules. The split and
  verification logic is asset-agnostic; the demo deliberately stays on
  testnet native XLM so judges can run it with zero funds and zero secrets.

## License

MIT — see `LICENSE`.
