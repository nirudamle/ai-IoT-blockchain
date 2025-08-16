// SPDX-License-Identifier: MIT
pragma solidity ^0.8.20;

contract BatchCommit {
    event BatchCommitted(
        bytes32 indexed rootHash,
        uint256 startTs,
        uint256 endTs,
        uint32 count,
        string modelVersion,
        address indexed committer
    );

    mapping(bytes32 => bool) public committedRoots;

    function commitBatch(
        bytes32 rootHash,
        uint256 startTs,
        uint256 endTs,
        uint32 count,
        string calldata modelVersion
    ) external {
        require(!committedRoots[rootHash], "Already committed");
        committedRoots[rootHash] = true;
        emit BatchCommitted(rootHash, startTs, endTs, count, modelVersion, msg.sender);
    }
}
