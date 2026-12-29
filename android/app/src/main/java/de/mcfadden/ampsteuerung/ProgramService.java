// Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
package de.mcfadden.ampsteuerung;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.app.Service;
import android.content.Intent;
import android.content.pm.ServiceInfo;
import android.net.wifi.WifiManager;
import android.os.Build;
import android.os.Handler;
import android.os.IBinder;
import android.os.Looper;
import android.os.PowerManager;
import android.util.Log;

import com.chaquo.python.PyException;
import com.chaquo.python.Python;
import com.chaquo.python.android.AndroidPlatform;

import java.io.File;

/** Keeps the program alive while it runs, also with the screen off. */
public class ProgramService extends Service {
    static final String ACTION_STOP = "stop";
    static volatile String fault = "";
    static volatile boolean isRunning;

    private static final String TAG = "Ampsteuerung";
    private static final String CHANNEL_ID = "l"; // Known to installed versions, do not change
    private static final int NOTIFICATION_ID = 1;
    private static final String PYTHON_MODULE = "start";
    private static final long EXIT_DELAY_MS = 600;

    private WifiManager.MulticastLock multicastLock;
    private WifiManager.WifiLock wifiLock;
    private PowerManager.WakeLock wakeLock;

    @Override
    public IBinder onBind(Intent intent) {
        return null;
    }

    @Override
    public int onStartCommand(Intent intent, int flags, int startId) {
        if (intent != null && ACTION_STOP.equals(intent.getAction())) {
            new Thread(ProgramService::stopProgram).start();
            if (!isRunning) {
                stopSelf();
            }
            return START_NOT_STICKY;
        }
        showNotification();
        if (!isRunning) {
            isRunning = true;
            fault = "";
            new Thread(this::runProgram).start();
        }
        return START_NOT_STICKY;
    }

    // ---------- Notification ----------

    private void showNotification() {
        Notification notification = createNotification();
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
            int type = ServiceInfo.FOREGROUND_SERVICE_TYPE_CONNECTED_DEVICE;
            startForeground(NOTIFICATION_ID, notification, type);
        } else {
            startForeground(NOTIFICATION_ID, notification);
        }
    }

    private Notification createNotification() {
        Intent open = new Intent(this, Start.class);
        Intent stop = new Intent(this, ProgramService.class).setAction(ACTION_STOP);
        int flags = PendingIntent.FLAG_IMMUTABLE;
        PendingIntent stopLater = PendingIntent.getService(this, 1, stop, flags);
        return createNotificationBuilder()
                .setSmallIcon(R.drawable.notification)
                .setContentTitle("Ampsteuerung läuft")
                .setContentText("Antippen zum Öffnen")
                .setOngoing(true)
                .setContentIntent(PendingIntent.getActivity(this, 0, open, flags))
                .addAction(new Notification.Action.Builder(null, "Beenden", stopLater).build())
                .build();
    }

    private Notification.Builder createNotificationBuilder() {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.O) {
            return new Notification.Builder(this);
        }
        NotificationChannel channel =
                new NotificationChannel(CHANNEL_ID, "Läuft", NotificationManager.IMPORTANCE_LOW);
        getSystemService(NotificationManager.class).createNotificationChannel(channel);
        return new Notification.Builder(this, CHANNEL_ID);
    }

    // ---------- Program ----------

    private void runProgram() {
        try {
            acquireLocks();
            NetworkBinding.start(this);
            File folder = ProgramFiles.unpack(this);
            if (!Python.isStarted()) {
                Python.start(new AndroidPlatform(this));
            }
            fault = Python.getInstance()
                    .getModule(PYTHON_MODULE)
                    .callAttr("run", folder.getAbsolutePath())
                    .toString();
        } catch (Throwable error) {
            // Whatever it was, for example a wrong processor type: show it instead of crashing
            Log.e(TAG, "start failed", error);
            fault = String.valueOf(error);
        }
        isRunning = false;
        stopForeground(true);
        stopSelf();
        if (fault.isEmpty()) {
            // Python cannot be started twice in one process
            new Handler(Looper.getMainLooper()).postDelayed(() -> System.exit(0), EXIT_DELAY_MS);
        }
    }

    private static void stopProgram() {
        if (!Python.isStarted()) {
            return;
        }
        try {
            Python.getInstance().getModule(PYTHON_MODULE).callAttr("stop");
        } catch (PyException error) {
            Log.w(TAG, "stop failed", error);
        }
    }

    // ---------- Locks ----------

    /** Without them Android drops broadcasts of the amplifiers and slows down with the screen off. */
    private void acquireLocks() {
        WifiManager wifi = (WifiManager) getApplicationContext().getSystemService(WIFI_SERVICE);
        if (wifi != null) {
            multicastLock = wifi.createMulticastLock("amp");
            multicastLock.acquire();
            wifiLock = wifi.createWifiLock(getWifiMode(), "amp");
            wifiLock.acquire();
        }
        PowerManager power = getSystemService(PowerManager.class);
        wakeLock = power.newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "amp:program");
        wakeLock.acquire();
    }

    private static int getWifiMode() {
        return Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q
                ? WifiManager.WIFI_MODE_FULL_LOW_LATENCY
                : WifiManager.WIFI_MODE_FULL_HIGH_PERF;
    }

    @Override
    public void onDestroy() {
        if (multicastLock != null && multicastLock.isHeld()) {
            multicastLock.release();
        }
        if (wifiLock != null && wifiLock.isHeld()) {
            wifiLock.release();
        }
        if (wakeLock != null && wakeLock.isHeld()) {
            wakeLock.release();
        }
        super.onDestroy();
    }
}
