// Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
package de.mcfadden.ampsteuerung;

import android.content.Context;

import java.io.File;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.util.zip.ZipEntry;
import java.util.zip.ZipInputStream;

/** The Python files are a ZIP inside the app. Data and presets of the user are never replaced. */
final class ProgramFiles {
    private static final int BUFFER_SIZE = 65536;

    private ProgramFiles() {}

    static File unpack(Context context) throws IOException {
        File folder = new File(context.getFilesDir(), "programm");
        createFolder(folder);
        try (ZipInputStream zip = new ZipInputStream(context.getAssets().open("programm.zip"))) {
            ZipEntry entry = zip.getNextEntry();
            while (entry != null) {
                unpackEntry(zip, entry, folder);
                entry = zip.getNextEntry();
            }
        }
        return folder;
    }

    private static void unpackEntry(InputStream zip, ZipEntry entry, File folder)
            throws IOException {
        File file = new File(folder, entry.getName());
        if (!file.getCanonicalPath().startsWith(folder.getCanonicalPath() + File.separator)) {
            throw new IOException("path outside of the folder: " + entry.getName());
        }
        if (entry.isDirectory()) {
            createFolder(file);
            return;
        }
        createFolder(file.getParentFile());
        try (OutputStream output = new FileOutputStream(file)) {
            byte[] buffer = new byte[BUFFER_SIZE];
            int size = zip.read(buffer);
            while (size > 0) {
                output.write(buffer, 0, size);
                size = zip.read(buffer);
            }
        }
    }

    private static void createFolder(File folder) throws IOException {
        if (!folder.isDirectory() && !folder.mkdirs()) {
            throw new IOException("cannot create " + folder);
        }
    }
}
