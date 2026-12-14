package PKG;

import android.Manifest;
import android.content.pm.PackageManager;
import android.os.Bundle;
import android.webkit.GeolocationPermissions;
import android.webkit.RenderProcessGoneDetail;
import android.webkit.WebView;
import androidx.core.app.ActivityCompat;
import androidx.core.content.ContextCompat;
import com.getcapacitor.BridgeActivity;
import com.getcapacitor.BridgeWebChromeClient;
import com.getcapacitor.BridgeWebViewClient;

// Copied in by app-apk.yml / app-release.yml (PKG = the app's package).
// 9 Dec: the page view's renderer stopping (Android killing it, or a crash) used to close the whole app: start the
//   screen again instead, only while the app is on screen (else on return), so it doesn't wake the app in the background.
// 14 Dec (Tom, S25 Ultra): "Use my location" in the site pages crashed the app. Capacitor's own location prompt asked
//   for precise + approximate location, but the app only declares approximate, so the answer never counted and it asked
//   again several times a second (seen on a test phone) until Android killed the app. Now: ask once for approximate
//   location and give the page the answer.
public class MainActivity extends BridgeActivity {
    private boolean restartOnReturn = false;
    private boolean shown = false;
    private static final int GEO_REQ = 4711;
    private String geoOrigin = null;
    private GeolocationPermissions.Callback geoCallback = null;

    private boolean hasLoc() {
        return ContextCompat.checkSelfPermission(this, Manifest.permission.ACCESS_COARSE_LOCATION) == PackageManager.PERMISSION_GRANTED
            || ContextCompat.checkSelfPermission(this, Manifest.permission.ACCESS_FINE_LOCATION) == PackageManager.PERMISSION_GRANTED;
    }

    @Override
    public void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        if (bridge == null) return;
        bridge.setWebViewClient(new BridgeWebViewClient(bridge) {
            @Override
            public boolean onRenderProcessGone(WebView view, RenderProcessGoneDetail detail) {
                try { ((android.view.ViewGroup) view.getParent()).removeView(view); view.destroy(); } catch (Exception e) {}
                if (shown) runOnUiThread(() -> recreate()); else restartOnReturn = true;
                return true;
            }
        });
        bridge.getWebView().setWebChromeClient(new BridgeWebChromeClient(bridge) {
            @Override
            public void onGeolocationPermissionsShowPrompt(String origin, GeolocationPermissions.Callback callback) {
                if (hasLoc()) { callback.invoke(origin, true, false); return; }
                if (geoCallback != null) { callback.invoke(origin, false, false); return; }   // already asking: no second request
                geoOrigin = origin; geoCallback = callback;
                ActivityCompat.requestPermissions(MainActivity.this, new String[] { Manifest.permission.ACCESS_COARSE_LOCATION }, GEO_REQ);
            }
        });
    }

    @Override
    public void onRequestPermissionsResult(int requestCode, String[] permissions, int[] grantResults) {
        if (requestCode == GEO_REQ) {
            GeolocationPermissions.Callback cb = geoCallback; String o = geoOrigin;
            geoCallback = null; geoOrigin = null;
            if (cb != null) cb.invoke(o, hasLoc(), false);
            return;
        }
        super.onRequestPermissionsResult(requestCode, permissions, grantResults);
    }

    @Override
    public void onResume() { super.onResume(); shown = true; if (restartOnReturn) { restartOnReturn = false; recreate(); } }

    @Override
    public void onPause() { shown = false; super.onPause(); }
}
