const hre = require("hardhat");

async function main() {
  const BatchCommit = await hre.ethers.getContractFactory("BatchCommit");
  const contract = await BatchCommit.deploy();
  await contract.waitForDeployment();  // Changed from deployed()
  console.log("BatchCommit deployed to:", await contract.getAddress());  // Changed from contract.address
}

main().catch((e) => {
  console.error(e);
  process.exit(1);
});