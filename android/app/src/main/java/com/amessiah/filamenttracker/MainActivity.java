package com.amessiah.filamenttracker;

import android.app.Activity;
import android.os.Bundle;
import android.webkit.JavascriptInterface;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.webkit.WebChromeClient;
import android.content.SharedPreferences;
import android.security.keystore.KeyGenParameterSpec;
import android.security.keystore.KeyProperties;
import android.util.Base64;

import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.security.KeyStore;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

import javax.crypto.Cipher;
import javax.crypto.KeyGenerator;
import javax.crypto.SecretKey;
import javax.crypto.spec.GCMParameterSpec;

public class MainActivity extends Activity {
    private static final String ALIAS = "filament-tracker-github-token";
    private static final String PATH = "tracker/snapshot.json";
    private final ExecutorService worker = Executors.newSingleThreadExecutor();
    private WebView web;
    private SharedPreferences prefs;

    @Override public void onCreate(Bundle state) {
        super.onCreate(state);
        prefs = getSharedPreferences("local", MODE_PRIVATE);
        web = new WebView(this);
        web.getSettings().setJavaScriptEnabled(true);
        web.getSettings().setDomStorageEnabled(true);
        web.getSettings().setAllowContentAccess(false);
        web.setWebChromeClient(new WebChromeClient());
        web.setWebViewClient(new WebViewClient() {
            @Override public boolean shouldOverrideUrlLoading(WebView view, String url) {
                return !url.startsWith("file:///android_asset/");
            }
        });
        web.addJavascriptInterface(new Bridge(), "Tracker");
        setContentView(web);
        web.loadUrl("file:///android_asset/index.html");
    }

    @Override protected void onDestroy() {
        worker.shutdownNow();
        web.destroy();
        super.onDestroy();
    }

    private SecretKey key() throws Exception {
        KeyStore store = KeyStore.getInstance("AndroidKeyStore");
        store.load(null);
        if (store.containsAlias(ALIAS)) return ((KeyStore.SecretKeyEntry) store.getEntry(ALIAS, null)).getSecretKey();
        KeyGenerator gen = KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, "AndroidKeyStore");
        gen.init(new KeyGenParameterSpec.Builder(ALIAS,
                KeyProperties.PURPOSE_ENCRYPT | KeyProperties.PURPOSE_DECRYPT)
                .setBlockModes(KeyProperties.BLOCK_MODE_GCM)
                .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE).build());
        return gen.generateKey();
    }

    private void storeToken(String token) throws Exception {
        Cipher cipher = Cipher.getInstance("AES/GCM/NoPadding");
        cipher.init(Cipher.ENCRYPT_MODE, key());
        byte[] iv = cipher.getIV();
        byte[] ciphertext = cipher.doFinal(token.getBytes(StandardCharsets.UTF_8));
        byte[] combined = new byte[iv.length + ciphertext.length];
        System.arraycopy(iv, 0, combined, 0, iv.length);
        System.arraycopy(ciphertext, 0, combined, iv.length, ciphertext.length);
        prefs.edit().putString("token", Base64.encodeToString(combined, Base64.NO_WRAP)).apply();
    }

    private String token() throws Exception {
        byte[] encrypted = Base64.decode(prefs.getString("token", ""), Base64.DEFAULT);
        if (encrypted.length < 29) throw new IllegalStateException("Enter a GitHub token");
        Cipher cipher = Cipher.getInstance("AES/GCM/NoPadding");
        cipher.init(Cipher.DECRYPT_MODE, key(), new GCMParameterSpec(128, encrypted, 0, 12));
        return new String(cipher.doFinal(encrypted, 12, encrypted.length - 12), StandardCharsets.UTF_8);
    }

    private void reply(String kind, JSONObject data) {
        try {
            data.put("kind", kind);
            String script = "window.trackerReply(" + JSONObject.quote(data.toString()) + ")";
            runOnUiThread(() -> web.evaluateJavascript(script, null));
        } catch (Exception ignored) { }
    }

    private void failure(Exception exc) {
        JSONObject result = new JSONObject();
        try { result.put("error", exc.getMessage()); } catch (Exception ignored) { }
        reply("error", result);
    }

    private JSONObject api(String method, JSONObject payload) throws Exception {
        String repo = prefs.getString("repo", "");
        String branch = prefs.getString("branch", "");
        String url = "https://api.github.com/repos/" + repo + "/contents/" + PATH;
        if ("GET".equals(method)) url += "?ref=" + java.net.URLEncoder.encode(branch, "UTF-8");
        HttpURLConnection connection = (HttpURLConnection) new URL(url).openConnection();
        connection.setConnectTimeout(15000);
        connection.setReadTimeout(20000);
        connection.setRequestProperty("Authorization", "Bearer " + token());
        connection.setRequestProperty("Accept", "application/vnd.github+json");
        connection.setRequestProperty("User-Agent", "FilamentTracker-Personal-Android");
        try {
            connection.setRequestMethod(method);
            if (payload != null) {
                connection.setDoOutput(true);
                connection.setRequestProperty("Content-Type", "application/json");
                try (OutputStream stream = connection.getOutputStream()) {
                    stream.write(payload.toString().getBytes(StandardCharsets.UTF_8));
                }
            }
            int status = connection.getResponseCode();
            if (status == 409 || status == 422) throw new IllegalStateException("Data changed on GitHub. Refresh before saving again.");
            if (status < 200 || status >= 300) throw new IllegalStateException("GitHub HTTP " + status);
            try (InputStream stream = connection.getInputStream(); ByteArrayOutputStream out = new ByteArrayOutputStream()) {
                byte[] buf = new byte[8192];
                int n;
                while ((n = stream.read(buf)) != -1) out.write(buf, 0, n);
                return new JSONObject(out.toString("UTF-8"));
            }
        } finally {
            connection.disconnect();
        }
    }

    public class Bridge {
        @JavascriptInterface public String config() {
            JSONObject result = new JSONObject();
            try {
                result.put("repo", prefs.getString("repo", ""));
                result.put("branch", prefs.getString("branch", ""));
                result.put("ready", !prefs.getString("token", "").isEmpty());
            } catch (Exception ignored) { }
            return result.toString();
        }

        @JavascriptInterface public void configure(String repo, String branch, String secret) {
            worker.execute(() -> {
                try {
                    if (!repo.matches("[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+") ||
                            !branch.matches("[A-Za-z0-9_.-]+")) throw new IllegalArgumentException("Check repository and branch");
                    if (secret.trim().isEmpty() && (prefs.getString("token", "").isEmpty() ||
                            !repo.equals(prefs.getString("repo", ""))))
                        throw new IllegalArgumentException("Enter a GitHub token");
                    if (!secret.trim().isEmpty()) storeToken(secret.trim());
                    prefs.edit().putString("repo", repo).putString("branch", branch).apply();
                    reply("configured", new JSONObject());
                } catch (Exception exc) { failure(exc); }
            });
        }

        @JavascriptInterface public void fetch() {
            worker.execute(() -> {
                try {
                    JSONObject file = api("GET", null);
                    byte[] bytes = Base64.decode(file.getString("content"), Base64.DEFAULT);
                    JSONObject result = new JSONObject();
                    result.put("sha", file.getString("sha"));
                    result.put("snapshot", new JSONObject(new String(bytes, StandardCharsets.UTF_8)));
                    reply("loaded", result);
                } catch (Exception exc) { failure(exc); }
            });
        }

        @JavascriptInterface public void save(String snapshot, String sha) {
            worker.execute(() -> {
                try {
                    JSONObject payload = new JSONObject();
                    payload.put("branch", prefs.getString("branch", ""));
                    payload.put("sha", sha);
                    payload.put("message", "Update filament tracker data from Android");
                    payload.put("content", Base64.encodeToString(snapshot.getBytes(StandardCharsets.UTF_8), Base64.NO_WRAP));
                    JSONObject answer = api("PUT", payload);
                    JSONObject result = new JSONObject();
                    result.put("sha", answer.getJSONObject("content").getString("sha"));
                    reply("saved", result);
                } catch (Exception exc) { failure(exc); }
            });
        }
    }
}
