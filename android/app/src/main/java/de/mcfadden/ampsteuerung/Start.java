// Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
package de.mcfadden.ampsteuerung;

import android.Manifest;
import android.app.Activity;
import android.content.ActivityNotFoundException;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.os.SystemClock;
import android.view.Gravity;
import android.view.View;
import android.widget.Button;
import android.widget.LinearLayout;
import android.widget.TextView;

import java.io.IOException;
import java.net.HttpURLConnection;
import java.net.Proxy;
import java.net.URL;

/**
 * Starts the service and opens the user interface in the browser. There, downloads, choosing files
 * and zoom work like on a computer.
 */
public class Start extends Activity {
    private static final String PAGE = "http://localhost:8770/";
    private static final String STATUS_PAGE = "http://127.0.0.1:8770/wer";
    private static final int MAX_STATUS_QUESTIONS = 240;
    private static final int STATUS_PAUSE_MS = 500;
    private static final int PADDING_DP = 24;

    private final Handler handler = new Handler(Looper.getMainLooper());
    private TextView status;
    private Button openButton;
    private boolean wasPageOpened;
    private volatile boolean wasStopped;

    @Override
    protected void onCreate(Bundle savedState) {
        super.onCreate(savedState);
        wasPageOpened = savedState != null;
        setContentView(createLayout());
        askForNotifications();
    }

    @Override
    protected void onResume() {
        super.onResume();
        if (!wasStopped) {
            startProgram();
        }
    }

    // ---------- Layout ----------

    private View createLayout() {
        int padding = (int) (PADDING_DP * getResources().getDisplayMetrics().density);
        LinearLayout layout = new LinearLayout(this);
        layout.setOrientation(LinearLayout.VERTICAL);
        layout.setGravity(Gravity.CENTER);
        layout.setPadding(padding, padding, padding, padding);

        status = createText("", 17);
        status.setPadding(0, padding / 2, 0, padding);
        openButton = createButton("Oberfläche öffnen", this::openPage);
        openButton.setEnabled(false);
        TextView hint =
                createText(
                        "Das Handy muss im WLAN der Amps sein. Beobachtung und Aufzeichnung laufen "
                                + "weiter, bis du hier oder in der Oberfläche beendest.",
                        14);
        hint.setPadding(0, padding, 0, 0);

        layout.addView(createText("Ampsteuerung", 28));
        layout.addView(status);
        layout.addView(openButton);
        layout.addView(createButton("Programm beenden", this::stopProgram));
        layout.addView(hint);
        return layout;
    }

    private TextView createText(String text, int size) {
        TextView view = new TextView(this);
        view.setText(text);
        view.setTextSize(size);
        view.setGravity(Gravity.CENTER);
        return view;
    }

    private Button createButton(String text, Runnable action) {
        Button button = new Button(this);
        button.setText(text);
        button.setOnClickListener(view -> action.run());
        return button;
    }

    private void askForNotifications() {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.TIRAMISU) {
            return;
        }
        String permission = Manifest.permission.POST_NOTIFICATIONS;
        if (checkSelfPermission(permission) != PackageManager.PERMISSION_GRANTED) {
            requestPermissions(new String[] {permission}, 1);
        }
    }

    // ---------- Program ----------

    private void startProgram() {
        if (!ProgramService.isRunning) {
            wasPageOpened = false;
        }
        Intent service = new Intent(this, ProgramService.class);
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            startForegroundService(service);
        } else {
            startService(service);
        }
        status.setText("Startet …");
        new Thread(this::waitForProgram).start();
    }

    private void stopProgram() {
        wasStopped = true;
        Intent stop = new Intent(this, ProgramService.class);
        startService(stop.setAction(ProgramService.ACTION_STOP));
        status.setText("Beendet. Die Amps behalten ihren Stand.");
        openButton.setEnabled(false);
    }

    private void waitForProgram() {
        for (int i = 0; i < MAX_STATUS_QUESTIONS && !wasStopped; i++) {
            if (!ProgramService.fault.isEmpty()) {
                showStatus("Start fehlgeschlagen: " + ProgramService.fault, false);
                return;
            }
            if (doesProgramAnswer()) {
                showStatus("Läuft", true);
                return;
            }
            SystemClock.sleep(STATUS_PAUSE_MS);
        }
        if (!wasStopped) {
            showStatus("Das Programm antwortet nicht. Bitte beenden und neu starten.", false);
        }
    }

    private static boolean doesProgramAnswer() {
        try {
            HttpURLConnection connection =
                    (HttpURLConnection) new URL(STATUS_PAGE).openConnection(Proxy.NO_PROXY);
            connection.setConnectTimeout(800);
            connection.setReadTimeout(1500);
            return connection.getResponseCode() == HttpURLConnection.HTTP_OK;
        } catch (IOException error) {
            return false; // Not started yet
        }
    }

    private void showStatus(String text, boolean isReady) {
        handler.post(
                () -> {
                    status.setText(text);
                    openButton.setEnabled(isReady);
                    if (isReady && !wasPageOpened && hasWindowFocus()) {
                        wasPageOpened = true;
                        openPage();
                    }
                });
    }

    private void openPage() {
        try {
            startActivity(new Intent(Intent.ACTION_VIEW, Uri.parse(PAGE)));
        } catch (ActivityNotFoundException error) {
            status.setText("Kein Browser gefunden. Adresse: " + PAGE);
        }
    }
}
