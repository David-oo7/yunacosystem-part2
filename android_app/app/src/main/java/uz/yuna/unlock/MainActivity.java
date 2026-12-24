package uz.yuna.unlock;

import android.Manifest;
import android.content.pm.PackageManager;
import android.graphics.Color;
import android.net.Uri;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.view.Gravity;
import android.widget.Button;
import android.widget.LinearLayout;
import android.widget.TextView;

import androidx.activity.result.ActivityResultLauncher;
import androidx.appcompat.app.AppCompatActivity;
import androidx.core.app.ActivityCompat;
import androidx.core.content.ContextCompat;

import com.journeyapps.barcodescanner.ScanContract;
import com.journeyapps.barcodescanner.ScanOptions;

import org.json.JSONObject;

import java.io.BufferedReader;
import java.io.InputStream;
import java.io.InputStreamReader;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URI;
import java.net.URL;
import java.net.URLDecoder;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.security.cert.X509Certificate;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

import javax.net.ssl.HttpsURLConnection;
import javax.net.ssl.SSLContext;
import javax.net.ssl.TrustManager;
import javax.net.ssl.X509TrustManager;

/**
 * Yuna Unlock: faqat qulf ekranidagi Yuna QR kodini o'qiydi va lokal HTTPS
 * serverga bir martalik /qr_unlock so'rovini yuboradi.
 */
public class MainActivity extends AppCompatActivity {
    private static final int REQ_CAMERA = 42;
    private static final int BG = Color.parseColor("#0B0614");
    private static final int FG = Color.parseColor("#E6D9FF");
    private static final int ACCENT = Color.parseColor("#7C3AED");
    private static final int MUTED = Color.parseColor("#B8A6D9");

    private final ExecutorService io = Executors.newSingleThreadExecutor();
    private final Handler ui = new Handler(Looper.getMainLooper());
    private Button scanBtn;
    private TextView status;

    private final ActivityResultLauncher<ScanOptions> scanLauncher =
            registerForActivityResult(new ScanContract(), result -> {
                if (result.getContents() != null) {
                    handleQr(result.getContents());
                }
            });

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        setContentView(buildLayout());
    }

    @Override
    protected void onDestroy() {
        io.shutdownNow();
        super.onDestroy();
    }

    private LinearLayout buildLayout() {
        LinearLayout root = new LinearLayout(this);
        root.setOrientation(LinearLayout.VERTICAL);
        root.setBackgroundColor(BG);
        root.setGravity(Gravity.CENTER);
        int pad = dp(28);
        root.setPadding(pad, pad, pad, pad);

        TextView title = new TextView(this);
        title.setText("YUNA UNLOCK");
        title.setTextColor(FG);
        title.setTextSize(28);
        title.setGravity(Gravity.CENTER);
        title.setLetterSpacing(0.12f);
        root.addView(title);

        TextView sub = new TextView(this);
        sub.setText("Faqat qulf ekranidagi QR kodni skanerlaydi");
        sub.setTextColor(MUTED);
        sub.setTextSize(14);
        sub.setGravity(Gravity.CENTER);
        sub.setPadding(0, dp(8), 0, dp(28));
        root.addView(sub);

        scanBtn = new Button(this);
        scanBtn.setText("QR kodni skanerlash");
        scanBtn.setTextSize(18);
        scanBtn.setTextColor(Color.WHITE);
        scanBtn.setBackgroundColor(ACCENT);
        scanBtn.setAllCaps(false);
        scanBtn.setPadding(dp(16), dp(16), dp(16), dp(16));
        scanBtn.setOnClickListener(v -> startScan());
        root.addView(scanBtn, new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT,
                LinearLayout.LayoutParams.WRAP_CONTENT));

        status = new TextView(this);
        status.setText("Qulf ekranidagi QR kodni skanerlang.");
        status.setTextColor(FG);
        status.setTextSize(15);
        status.setGravity(Gravity.CENTER);
        status.setPadding(dp(8), dp(24), dp(8), dp(24));
        root.addView(status);

        TextView foot = new TextView(this);
        foot.setText("Telefon kompyuter bilan bir xil Wi-Fi tarmog'ida bo'lsin.");
        foot.setTextColor(MUTED);
        foot.setTextSize(12);
        foot.setGravity(Gravity.CENTER);
        root.addView(foot);

        return root;
    }

    private int dp(int value) {
        return Math.round(value * getResources().getDisplayMetrics().density);
    }

    private void startScan() {
        if (ContextCompat.checkSelfPermission(this, Manifest.permission.CAMERA)
                != PackageManager.PERMISSION_GRANTED) {
            ActivityCompat.requestPermissions(
                    this, new String[]{Manifest.permission.CAMERA}, REQ_CAMERA);
            return;
        }
        launchScanner();
    }

    @Override
    public void onRequestPermissionsResult(int requestCode, String[] permissions,
                                           int[] grantResults) {
        super.onRequestPermissionsResult(requestCode, permissions, grantResults);
        if (requestCode != REQ_CAMERA) {
            return;
        }
        if (grantResults.length > 0 && grantResults[0] == PackageManager.PERMISSION_GRANTED) {
            launchScanner();
        } else {
            setStatus("Kamera ruxsati kerak.", Color.parseColor("#FFB86B"));
        }
    }

    private void launchScanner() {
        ScanOptions options = new ScanOptions();
        options.setDesiredBarcodeFormats(ScanOptions.QR_CODE);
        options.setPrompt("Qulf ekranidagi QR kodni skanerlang");
        options.setBeepEnabled(false);
        options.setOrientationLocked(true);
        options.setBarcodeImageEnabled(false);
        scanLauncher.launch(options);
    }

    private void setStatus(String text, int color) {
        status.setText(text);
        status.setTextColor(color);
    }

    private void handleQr(String contents) {
        try {
            URI uri = URI.create(contents.trim());
            String scheme = uri.getScheme();
            String host = uri.getHost();
            String path = uri.getPath();
            int port = uri.getPort();
            if (port < 0) {
                port = 8765;
            }
            if (scheme == null || !scheme.equalsIgnoreCase("https") || host == null) {
                setStatus("Bu Yuna qulf QR kodi emas.", Color.parseColor("#FF6B8B"));
                return;
            }
            String code = null;
            String fp = "";
            String sig = "";
            String query = uri.getRawQuery();
            if (query != null) {
                for (String part : query.split("&")) {
                    int eq = part.indexOf('=');
                    if (eq <= 0) {
                        continue;
                    }
                    String key = URLDecoder.decode(part.substring(0, eq), "UTF-8");
                    String val = URLDecoder.decode(part.substring(eq + 1), "UTF-8");
                    if ("qr".equals(key)) {
                        code = val;
                    } else if ("fp".equals(key)) {
                        fp = val;
                    } else if ("sig".equals(key)) {
                        sig = val;
                    }
                }
            }
            if (code == null || !code.matches("\\d{6}")) {
                setStatus("Bu Yuna qulf QR kodi emas.", Color.parseColor("#FF6B8B"));
                return;
            }
            final String base = "https://" + host + ":" + port;
            final boolean renderRelay = path != null && path.contains("/api/v1/phone/qr_unlock");
            final String endpoint = renderRelay
                    ? "https://" + host + (uri.getPort() < 0 ? "" : ":" + port) + path
                    : base + "/qr_unlock";
            final String pairCode = code;
            final String pin = fp.toLowerCase().replace(":", "").trim();
            scanBtn.setEnabled(false);
            setStatus("Tekshirilmoqda...", FG);
            io.execute(() -> {
                try {
                    JSONObject body = new JSONObject();
                    body.put("code", pairCode);
                    if (renderRelay) {
                        body.put("signature", sig);
                    }
                    JSONObject resp = postJson(endpoint, body, renderRelay ? "" : pin);
                    boolean ok = resp.optBoolean("ok", false);
                    boolean already = resp.optBoolean("already", false);
                    if (!ok) {
                        throw new Exception(resp.optString("error", "Qulf ochilmadi."));
                    }
                    ui.post(() -> setStatus(
                            already ? "Qulf allaqachon ochiq." : "Qulf ochildi ✓",
                            Color.parseColor("#7CFFB2")));
                } catch (Exception exc) {
                    String msg = exc.getMessage();
                    if (msg == null || msg.isEmpty()) {
                        msg = "Ulanish xatosi.";
                    }
                    final String shown = friendlyNetworkError(msg, host, port);
                    ui.post(() -> setStatus("Xato: " + shown, Color.parseColor("#FF6B8B")));
                } finally {
                    ui.post(() -> scanBtn.setEnabled(true));
                }
            });
        } catch (Exception exc) {
            setStatus("QR kod o'qilmadi.", Color.parseColor("#FF6B8B"));
        }
    }

    private String friendlyNetworkError(String message, String host, int port) {
        String lower = message.toLowerCase(java.util.Locale.ROOT);
        if (lower.contains("timeout") || lower.contains("failed to connect")
                || lower.contains("unable to resolve host") || lower.contains("network is unreachable")) {
            return "Kompyuterga ulanib bo'lmadi (" + host + ":" + port
                    + "). Bir xil Wi-Fi va Windows Firewall ruxsatini tekshiring.";
        }
        return message;
    }

    private JSONObject postJson(String urlText, JSONObject payload, String pin)
            throws Exception {
        URL url = new URL(urlText);
        HttpURLConnection raw = (HttpURLConnection) url.openConnection();
        if (raw instanceof HttpsURLConnection) {
            HttpsURLConnection conn = (HttpsURLConnection) raw;
            TrustManager tm = pin.isEmpty()
                    ? new TrustAllManager()
                    : new PinTrustManager(pin);
            SSLContext sc = SSLContext.getInstance("TLS");
            sc.init(null, new TrustManager[]{tm}, new java.security.SecureRandom());
            conn.setSSLSocketFactory(sc.getSocketFactory());
            conn.setHostnameVerifier((hostname, session) -> true);
        }
        HttpURLConnection conn = raw;
        conn.setConnectTimeout(5000);
        conn.setReadTimeout(8000);
        conn.setRequestMethod("POST");
        conn.setDoOutput(true);
        conn.setRequestProperty("Content-Type", "application/json");
        byte[] data = payload.toString().getBytes(StandardCharsets.UTF_8);
        try (OutputStream out = conn.getOutputStream()) {
            out.write(data);
        }
        int statusCode = conn.getResponseCode();
        InputStream stream = statusCode >= 400 ? conn.getErrorStream() : conn.getInputStream();
        StringBuilder text = new StringBuilder();
        if (stream != null) {
            try (BufferedReader br = new BufferedReader(
                    new InputStreamReader(stream, StandardCharsets.UTF_8))) {
                String line;
                while ((line = br.readLine()) != null) {
                    text.append(line);
                }
            }
        }
        conn.disconnect();
        JSONObject resp = new JSONObject(text.toString());
        if (statusCode >= 400) {
            throw new Exception(resp.optString("error", "HTTP " + statusCode));
        }
        return resp;
    }

    /** Sertifikatning SHA-256 izini QR ichidagi iz bilan solishtiradi. */
    private static class PinTrustManager implements X509TrustManager {
        private final String expected;

        PinTrustManager(String expected) {
            this.expected = expected;
        }

        @Override
        public void checkClientTrusted(X509Certificate[] chain, String authType) {
        }

        @Override
        public void checkServerTrusted(X509Certificate[] chain, String authType)
                throws java.security.cert.CertificateException {
            try {
                if (chain == null || chain.length == 0) {
                    throw new java.security.cert.CertificateException("Sertifikat yo'q");
                }
                MessageDigest md = MessageDigest.getInstance("SHA-256");
                byte[] digest = md.digest(chain[0].getEncoded());
                StringBuilder hex = new StringBuilder();
                for (byte b : digest) {
                    hex.append(String.format("%02x", b));
                }
                if (!hex.toString().equals(expected)) {
                    throw new java.security.cert.CertificateException(
                            "Sertifikat izi mos kelmadi");
                }
            } catch (java.security.cert.CertificateException e) {
                throw e;
            } catch (Exception e) {
                throw new java.security.cert.CertificateException(e);
            }
        }

        @Override
        public X509Certificate[] getAcceptedIssuers() {
            return new X509Certificate[0];
        }
    }

    private static class TrustAllManager implements X509TrustManager {
        @Override
        public void checkClientTrusted(X509Certificate[] chain, String authType) {
        }

        @Override
        public void checkServerTrusted(X509Certificate[] chain, String authType) {
        }

        @Override
        public X509Certificate[] getAcceptedIssuers() {
            return new X509Certificate[0];
        }
    }
}
