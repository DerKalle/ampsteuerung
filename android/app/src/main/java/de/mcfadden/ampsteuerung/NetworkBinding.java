// Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
package de.mcfadden.ampsteuerung;

import android.content.Context;
import android.net.ConnectivityManager;
import android.net.Network;
import android.net.NetworkCapabilities;
import android.net.NetworkRequest;
import android.util.Log;

/**
 * Binds the program to the network of the amplifiers. It mostly has no internet, so Android would
 * send everything over the mobile network. A LAN adapter is preferred to WLAN.
 */
final class NetworkBinding extends ConnectivityManager.NetworkCallback {
    private final ConnectivityManager manager;
    private final int transport;

    private NetworkBinding(ConnectivityManager manager, int transport) {
        this.manager = manager;
        this.transport = transport;
    }

    static void start(Context context) {
        ConnectivityManager manager = context.getSystemService(ConnectivityManager.class);
        int[] transports = {
            NetworkCapabilities.TRANSPORT_WIFI, NetworkCapabilities.TRANSPORT_ETHERNET
        };
        for (int transport : transports) {
            NetworkRequest request =
                    new NetworkRequest.Builder()
                            .addTransportType(transport)
                            .removeCapability(NetworkCapabilities.NET_CAPABILITY_INTERNET)
                            .build();
            try {
                manager.registerNetworkCallback(request, new NetworkBinding(manager, transport));
            } catch (RuntimeException error) {
                // The default network of the system stays, which is right in most cases
                Log.w("Ampsteuerung", "network not available", error);
            }
        }
    }

    @Override
    public void onAvailable(Network network) {
        if (transport == NetworkCapabilities.TRANSPORT_ETHERNET || !isBoundToLan()) {
            manager.bindProcessToNetwork(network);
        }
    }

    @Override
    public void onLost(Network network) {
        if (network.equals(manager.getBoundNetworkForProcess())) {
            manager.bindProcessToNetwork(null);
        }
    }

    private boolean isBoundToLan() {
        Network network = manager.getBoundNetworkForProcess();
        if (network == null) {
            return false;
        }
        NetworkCapabilities capabilities = manager.getNetworkCapabilities(network);
        return capabilities != null
                && capabilities.hasTransport(NetworkCapabilities.TRANSPORT_ETHERNET);
    }
}
