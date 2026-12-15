#!/usr/bin/env python3
"""OrbitSplit — atomic revenue splits on Stellar.

One Stellar transaction pays every contributor at once. If any leg fails,
none of them settle, so a creator / agent team never ends up half-paid.

Demo mode (default) is fully self-contained on Stellar *testnet*:
it creates throwaway accounts, funds them from Friendbot (free test XLM),
executes one multi-operation split transaction, then verifies the result
back from Horizon and prints the transaction hash judges can check.

No mainnet funds, no secrets in the repo: demo keys are generated in
memory, used once, and never written to disk.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from decimal import Decimal, ROUND_DOWN

HORIZON_TESTNET = "https://horizon-testnet.stellar.org"
FRIENDBOT = "https://friendbot.stellar.org"
EXPLORER = "https://stellar.expert/explorer/testnet/tx/"
STROOPS = Decimal(10_000_000)  # 1 XLM = 10^7 stroops, Stellar's smallest unit


@dataclass(frozen=True)
class Share:
    label: str
    bps: int  # basis points; all shares must sum to 10_000


def split_amount(total_xlm: Decimal, shares: list[Share]) -> list[Decimal]:
    """Split `total_xlm` by basis points, exact to the stroop.

    Rounding dust goes to the first share so the legs always sum
    exactly to the total — no stroop is created or lost.
    """
    if sum(s.bps for s in shares) != 10_000:
        raise ValueError("shares must sum to 10000 bps")
    if total_xlm <= 0:
        raise ValueError("total must be positive")
    total_stroops = int((total_xlm * STROOPS).to_integral_value(rounding=ROUND_DOWN))
    legs = [total_stroops * s.bps // 10_000 for s in shares]
    legs[0] += total_stroops - sum(legs)
    if any(leg <= 0 for leg in legs):
        raise ValueError("a share rounds to zero; increase the total or rebalance")
    return [Decimal(leg) / STROOPS for leg in legs]


def invoice_memo(invoice_id: str) -> bytes:
    """32-byte memo hash binding the on-chain tx to an off-chain invoice."""
    return hashlib.sha256(f"orbitsplit:{invoice_id}".encode()).digest()


_UA = {"User-Agent": "Mozilla/5.0 (compatible; OrbitSplit/1.0)"}


def _get_json(url: str, timeout: int = 30) -> dict:
    req = urllib.request.Request(url, headers=_UA)
    with urllib.request.urlopen(req, timeout=timeout) as r:  # noqa: S310 (fixed hosts)
        return json.loads(r.read().decode())


def fund_testnet_account(public_key: str) -> None:
    _get_json(f"{FRIENDBOT}/?addr={public_key}")


def balance_xlm(public_key: str) -> Decimal:
    acct = _get_json(f"{HORIZON_TESTNET}/accounts/{public_key}")
    for bal in acct["balances"]:
        if bal["asset_type"] == "native":
            return Decimal(bal["balance"])
    return Decimal(0)


TESTNET_PASSPHRASE = "Test SDF Network ; September 2015"


def run_demo(total: Decimal, shares: list[Share], invoice_id: str) -> dict:
    import urllib.parse

    from stellar_min import Keypair, build_payment_tx

    payer = Keypair.random()
    recipients = [(s, Keypair.random()) for s in shares]

    print(f"[1/4] Creating + funding {1 + len(recipients)} testnet accounts via Friendbot…")
    fund_testnet_account(payer.public_key)
    for _, kp in recipients:
        fund_testnet_account(kp.public_key)
    before = {kp.public_key: balance_xlm(kp.public_key) for _, kp in recipients}

    legs = split_amount(total, shares)
    print(f"[2/4] Splitting {total} XLM for invoice {invoice_id!r} in ONE transaction:")
    for (share, kp), amount in zip(recipients, legs):
        print(f"      {share.label:<14} {share.bps / 100:>5.1f}%  {amount} XLM  -> {kp.public_key}")

    acct = _get_json(f"{HORIZON_TESTNET}/accounts/{payer.public_key}")
    sequence = int(acct["sequence"]) + 1
    envelope = build_payment_tx(
        source=payer,
        sequence=sequence,
        payments=[(kp.public_key, int(amount * STROOPS))
                  for (_, kp), amount in zip(recipients, legs)],
        memo_hash=invoice_memo(invoice_id),
        network_passphrase=TESTNET_PASSPHRASE,
        max_time=int(time.time()) + 600,
    )

    print("[3/4] Submitting to Stellar testnet…")
    body = urllib.parse.urlencode({"tx": envelope}).encode()
    resp = None
    for attempt in range(4):  # resubmitting the same envelope is safe (sequence number)
        req = urllib.request.Request(
            f"{HORIZON_TESTNET}/transactions", data=body,
            headers={**_UA, "Content-Type": "application/x-www-form-urlencoded"})
        try:
            with urllib.request.urlopen(req, timeout=120) as r:  # noqa: S310 (fixed host)
                resp = json.loads(r.read().decode())
            break
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode(errors="replace")
            if "tx_bad_seq" in detail and attempt:
                raise SystemExit("transaction already landed on a previous attempt; "
                                 "check the recipient accounts on Horizon") from exc
            raise SystemExit(f"Horizon rejected the transaction: {detail}") from exc
        except (TimeoutError, ConnectionError, urllib.error.URLError):
            if attempt == 3:
                raise
            print(f"      submit timed out, retrying ({attempt + 1}/3)…")
            time.sleep(3)
    tx_hash = resp["hash"]
    print(f"      tx hash : {tx_hash}")
    print(f"      explorer: {EXPLORER}{tx_hash}")

    print("[4/4] Verifying recipient balances on Horizon…")
    time.sleep(2)
    rows = []
    for (share, kp), amount in zip(recipients, legs):
        after = balance_xlm(kp.public_key)
        delta = after - before[kp.public_key]
        ok = delta == amount
        print(f"      {share.label:<14} expected +{amount}  actual +{delta}  {'OK' if ok else 'MISMATCH'}")
        rows.append({
            "label": share.label, "bps": share.bps, "amount_xlm": str(amount),
            "destination": kp.public_key, "balance_delta_xlm": str(delta), "verified": ok,
        })
    if not all(r["verified"] for r in rows):
        raise SystemExit("verification failed: a leg did not settle as expected")

    receipt = {
        "tool": "OrbitSplit", "network": "stellar-testnet", "invoice_id": invoice_id,
        "memo_hash_sha256": invoice_memo(invoice_id).hex(),
        "total_xlm": str(total), "payer": payer.public_key,
        "tx_hash": tx_hash, "explorer": f"{EXPLORER}{tx_hash}",
        "ledger": resp.get("ledger"), "legs": rows,
    }
    print("\nReceipt:\n" + json.dumps(receipt, indent=2))
    return receipt


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Atomic revenue splits on Stellar (testnet demo).")
    p.add_argument("--total", type=Decimal, default=Decimal("25"),
                   help="total XLM to split (default 25 testnet XLM)")
    p.add_argument("--invoice", default="demo-invoice-001", help="invoice id bound into the memo hash")
    p.add_argument("--shares", default="creator:6000,editor:2500,platform:1500",
                   help="comma list label:bps, must sum to 10000")
    p.add_argument("--receipt", default="", help="optional path to write the JSON receipt")
    args = p.parse_args(argv)
    shares = [Share(label.strip(), int(bps)) for label, bps in
              (part.split(":") for part in args.shares.split(","))]
    receipt = run_demo(args.total, shares, args.invoice)
    if args.receipt:
        with open(args.receipt, "w", encoding="utf-8") as fh:
            json.dump(receipt, fh, indent=2)
        print(f"\nReceipt written to {args.receipt}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
