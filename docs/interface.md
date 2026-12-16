# The BE550 interface

**Dashboard** opens immediately after sign-in. The first row summarizes the uplink, system load, memory, radios, signal and storage. Select a network path node or a radio card to see its details. **Status → System Details** shows firmware, kernel, hardware, storage and Ethernet port state.

**Clients** has a tab for each SSID, including a shared tab for a network advertised on more than one band. **Wired** shows Ethernet clients and **All clients** combines them with wireless clients. The search box narrows the current tab. The wireless badge updates from the associated link frequencies when the router's kernel reports them. When association information is incomplete, the dashboard uses the radio information available to it. Client traffic, retry counts and quality indicators are measurements from the router's view of the link.

**Network → Wireless** manages SSIDs, security, channels and visibility. Hidden SSIDs may require manual entry on the client. **Network → DHCP and DNS** manages static leases with host names, MAC addresses and fixed IPs. Choose **Appearance** for screen text size, color scheme and animation preferences.

## Mobile dashboard

The same dashboard and controls adapt to a narrow viewport.

![Vantage dashboard in the 390-pixel-wide mobile layout](images/dashboard-mobile.png)

## HTTPS sign-in

Select **Remember Me** on a trusted device to keep the current session between visits. The HTTPS cookie is Secure, HttpOnly and SameSite=Strict. Logout invalidates the server-side session. Clearing browser data, cookie expiration and a server session reset can also require sign-in again. Leave the box clear for the ordinary LuCI session.

![BE550 sign-in with the Remember Me checkbox](images/sign-in.png)

The images show the release interface using an offline demonstration network.
