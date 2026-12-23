#!/usr/bin/env python3
# Copyright (c) 2026 The BTX developers
# Distributed under the MIT software license, see the accompanying
# file COPYING or https://opensource.org/license/mit/.
"""Submit the largest default block template through submitblock.

A pool returns a solved block as hex in a JSON-RPC request, so a full block
needs a request body of about 48 MB. rpc_submitblock_http_body.py and
interface_http.py check the body limit of the HTTP server. This test submits a
valid block: it fills the default template with 295-input merges, solves it and
checks that submitblock makes it the tip.
"""

from decimal import Decimal

from test_framework.blocktools import REGTEST_GENERIC_P2P_MATMUL_ARGS
from test_framework.messages import tx_from_hex
from test_framework.test_framework import BitcoinTestFramework
from test_framework.util import (
    assert_equal,
    assert_greater_than,
)

MAX_BLOCK_SERIALIZED_SIZE = 24_000_000
# Each merge is about 1.1 MB. 21 fit into a block.
INPUTS_PER_MERGE = 295
MERGES = 22
COIN_VALUE = Decimal("0.01")
MERGE_FEE = Decimal("0.025")


class SubmitLargeBlockTest(BitcoinTestFramework):
    def add_options(self, parser):
        self.add_wallet_options(parser, legacy=False)

    def set_test_params(self):
        self.num_nodes = 1
        self.setup_clean_chain = True
        self.rpc_timeout = 600
        # Only to mine the setup blocks faster.
        self.extra_args = [REGTEST_GENERIC_P2P_MATMUL_ARGS]

    def skip_test_if_missing_module(self):
        self.skip_if_no_wallet()

    def sign_and_send(self, raw_tx):
        signed = self.nodes[0].signrawtransactionwithwallet(raw_tx)
        assert_equal(signed["complete"], True)
        return self.nodes[0].sendrawtransaction(signed["hex"])

    def create_coins(self, address):
        """Create INPUTS_PER_MERGE coins of COIN_VALUE for each merge."""
        node = self.nodes[0]
        merges = []
        for coinbase in node.listunspent()[:MERGES]:
            change = coinbase["amount"] - COIN_VALUE * INPUTS_PER_MERGE - Decimal("0.01")
            raw_tx = node.createrawtransaction(
                [{"txid": coinbase["txid"], "vout": coinbase["vout"]}],
                [{address: COIN_VALUE}, {node.getnewaddress(): change}],
            )
            tx = tx_from_hex(raw_tx)
            # createrawtransaction does not accept a duplicate address.
            tx.vout = tx.vout[:1] * INPUTS_PER_MERGE + tx.vout[1:]
            txid = self.sign_and_send(tx.serialize().hex())
            merges.append([{"txid": txid, "vout": n} for n in range(INPUTS_PER_MERGE)])
        self.generate(node, 1)
        return merges

    def run_test(self):
        node = self.nodes[0]
        address = node.getnewaddress()
        self.generatetoaddress(node, 100 + MERGES, address)

        self.log.info("Fill the mempool with more than one block of merges")
        for inputs in self.create_coins(address):
            merged = COIN_VALUE * INPUTS_PER_MERGE - MERGE_FEE
            self.sign_and_send(node.createrawtransaction(inputs, [{address: merged}]))
        assert_greater_than(node.getmempoolinfo()["bytes"], MAX_BLOCK_SERIALIZED_SIZE)

        self.log.info("Solve a block with the transactions of the default template")
        template = node.getblocktemplate({"rules": ["segwit"]})
        txids = [tx["txid"] for tx in template["transactions"]]
        assert_equal(len(txids), MERGES - 1)
        solved = node.generateblock(output=address, transactions=txids, submit=False, called_by_framework=True)

        self.log.info(f"Submit the block of {len(solved['hex']) // 2} bytes")
        assert_equal(node.submitblock(solved["hex"]), None)
        assert_equal(node.getbestblockhash(), solved["hash"])


if __name__ == "__main__":
    SubmitLargeBlockTest(__file__).main()
