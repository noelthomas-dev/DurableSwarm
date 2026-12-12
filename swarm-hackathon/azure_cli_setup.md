**Azure CLI setup (5 min)**

You need your hack-user login and to have finished the portal sign-in (new password + MFA) from the earlier message first.

**1. Install the Azure CLI**
- Mac: `brew update && brew install azure-cli`
- Linux (Ubuntu/Debian): `curl -sL https://aka.ms/InstallAzureCLIDeb | sudo bash`
- Windows: `winget install --exact --id Microsoft.AzureCLI` (open a new terminal after)

Check it worked: `az version`

**2. Log in**
```
az login --tenant 51ea4dd6-b6d2-48e7-8301-5778b7d1611a --use-device-code
```
It prints a code. Open https://microsoft.com/devicelogin, enter the code, and sign in as your `hack-userNN@harshitgupta890gmail.onmicrosoft.com` account (use a private window so it doesn't pick your personal account).

**3. Pick our subscription**
```
az account set --subscription d3f36a80-2209-4442-98a1-15e99d83d927
```

**4. Check you can see the team VM**
```
az vm show -g swarm-team-rg-wus -n swarm-team-vm -d --query "{state:powerState, ip:publicIps}" -o table
```
You should see `VM running` and `20.245.219.145`. If you get a permissions error, wait 5 minutes (new access takes a moment) and try again.

**Useful commands**
- Turn VM on: `az vm start -g swarm-team-rg-wus -n swarm-team-vm`
- Turn VM off (stops billing): `az vm deallocate -g swarm-team-rg-wus -n swarm-team-vm`

We now have 2 resource groups: `hack-rg` (West US 3) and `swarm-team-rg-wus` (West US, the team VM). You're Owner on both.
