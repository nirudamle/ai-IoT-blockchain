from web3 import Web3
import json

class BlockchainWriter:
    def __init__(self, cfg):
        self.w3 = Web3(Web3.HTTPProvider(cfg["rpc_url"]))
        self.addr = Web3.to_checksum_address(cfg["contract_address"])
        # load ABI from compiled artifact you’ll copy over
        with open("../blockchain/artifacts/contracts/BatchCommit.sol/BatchCommit.json") as f:
            abi = json.load(f)["abi"]
        self.contract = self.w3.eth.contract(address=self.addr, abi=abi)
        self.sender = self.w3.eth.accounts[0]  # Hardhat default

    def commit_batch(self, root_hex, start_ts, end_ts, count, model_ver):
        # root_hex -> bytes32
        root_bytes = bytes.fromhex(root_hex)
        tx = self.contract.functions.commitBatch(
            root_bytes, int(start_ts), int(end_ts), int(count), str(model_ver)
        ).build_transaction({
            "from": self.sender,
            "nonce": self.w3.eth.get_transaction_count(self.sender),
            "gas": 3_000_000
        })
        signed = self.w3.eth.account.sign_transaction(tx, private_key=None)  # Hardhat allows unlocked accounts
        # when accounts are unlocked, you can just send:
        tx_hash = self.w3.eth.send_transaction(tx)
        receipt = self.w3.eth.wait_for_transaction_receipt(tx_hash)
        return receipt.transactionHash.hex()
