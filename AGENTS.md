# OrbitSplit — judge / agent runbook

- Run the demo (Stellar testnet, free Friendbot XLM, zero dependencies):
  `python3 orbit_split.py --receipt receipt.json`
- Offline tests: `python3 -m unittest -v`
- Verified testnet tx: `755b91d3eaafcd00c18a9a73e7db7de730069ca7b51849a98b69d27b437b7263`
  (https://stellar.expert/explorer/testnet/tx/755b91d3eaafcd00c18a9a73e7db7de730069ca7b51849a98b69d27b437b7263)
- No secrets or env vars needed. Demo keys are generated in memory only.
- Code map: `orbit_split.py` (split logic + CLI + Horizon verification),
  `stellar_min.py` (Ed25519 / StrKey / XDR, zero-dependency),
  `test_orbit_split.py` (offline unit tests).
