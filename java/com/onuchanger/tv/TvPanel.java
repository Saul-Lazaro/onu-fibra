package com.onuchanger.tv;

import android.app.Activity;
import android.content.pm.ActivityInfo;
import android.graphics.Color;
import android.os.Build;
import android.view.KeyEvent;
import android.view.View;
import android.view.ViewGroup;
import android.view.WindowManager;
import android.webkit.ValueCallback;
import android.webkit.WebResourceError;
import android.webkit.WebResourceRequest;
import android.webkit.WebChromeClient;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.FrameLayout;

/**
 * Cable Maxs (TV en vivo) dentro de MaxsFibra.
 *
 * Abre la página de Cable Maxs en un WebView encima de la app (Kivy/SDL), con la misma
 * configuración que la app original (com.cablemaxs.tv.MainActivity): video a pantalla
 * completa, sin pausa por los botones del control, canal arriba/abajo, menú = lista de
 * canales y botón atrás que primero cierra los paneles de la página y luego vuelve a MaxsFibra.
 */
public class TvPanel {
    private static Activity act;
    private static FrameLayout root;
    private static WebView web;
    private static View customView;
    private static WebChromeClient.CustomViewCallback customCallback;
    private static int prevOrientation = ActivityInfo.SCREEN_ORIENTATION_PORTRAIT;
    private static int prevUi = 0;

    public static boolean isOpen() {
        return root != null;
    }

    public static void open(final Activity a, final String url) {
        a.runOnUiThread(new Runnable() {
            @Override
            public void run() {
                if (root != null) return;
                act = a;
                prevOrientation = a.getRequestedOrientation();
                prevUi = a.getWindow().getDecorView().getSystemUiVisibility();
                a.getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
                a.setRequestedOrientation(ActivityInfo.SCREEN_ORIENTATION_FULL_SENSOR);

                root = new FrameLayout(a);
                root.setBackgroundColor(Color.parseColor("#1b2330"));
                web = new WebView(a);
                web.setBackgroundColor(Color.parseColor("#1b2330"));
                root.addView(web, new FrameLayout.LayoutParams(
                        ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT));

                WebSettings s = web.getSettings();
                s.setJavaScriptEnabled(true);
                s.setDomStorageEnabled(true);
                s.setDatabaseEnabled(true);
                s.setMediaPlaybackRequiresUserGesture(false);
                s.setAllowFileAccess(true);
                s.setAllowFileAccessFromFileURLs(true);
                s.setAllowUniversalAccessFromFileURLs(true);
                s.setLoadWithOverviewMode(true);
                s.setUseWideViewPort(true);
                s.setCacheMode(WebSettings.LOAD_DEFAULT);
                if (Build.VERSION.SDK_INT >= 21) {
                    s.setMixedContentMode(WebSettings.MIXED_CONTENT_ALWAYS_ALLOW);
                }
                web.setWebViewClient(new WebViewClient() {
                    @Override
                    public void onReceivedError(WebView view, WebResourceRequest req, WebResourceError err) {
                        if (req == null || !req.isForMainFrame()) return;
                        String msg = "<html><body style='background:#1b2330;color:#fff;font-family:sans-serif;"
                                + "text-align:center;padding:40px 20px'><h2>Cable Maxs no se pudo abrir</h2>"
                                + "<p>Código: " + err.getErrorCode() + " · " + err.getDescription() + "</p>"
                                + "<p style='color:#9ab'>" + req.getUrl() + "</p>"
                                + "<p>Toca atrás para volver a MaxsFibra.</p></body></html>";
                        view.loadDataWithBaseURL(null, msg, "text/html", "utf-8", null);
                    }
                });
                web.setWebChromeClient(new WebChromeClient() {
                    @Override
                    public void onShowCustomView(View view, CustomViewCallback callback) {
                        if (customView != null) { callback.onCustomViewHidden(); return; }
                        customView = view;
                        customCallback = callback;
                        root.addView(view, new FrameLayout.LayoutParams(
                                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT));
                        view.setFocusable(true);
                        view.setFocusableInTouchMode(true);
                        view.setOnKeyListener(KEYS);
                        view.requestFocus();
                        web.setVisibility(View.GONE);
                        hideSystemUi();
                    }

                    @Override
                    public void onHideCustomView() {
                        exitCustomView();
                    }
                });
                web.setOnKeyListener(KEYS);
                web.setFocusable(true);
                web.setFocusableInTouchMode(true);

                a.addContentView(root, new ViewGroup.LayoutParams(
                        ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT));
                web.requestFocus();
                web.loadUrl(url);
                hideSystemUi();
            }
        });
    }

    /** Cierra Cable Maxs y vuelve a MaxsFibra. */
    public static void close() {
        if (act == null) return;
        act.runOnUiThread(new Runnable() {
            @Override
            public void run() {
                if (root == null) return;
                if (customView != null) exitCustomView();
                try { web.evaluateJavascript("window.__pause&&window.__pause()", null); } catch (Exception e) { }
                ViewGroup parent = (ViewGroup) root.getParent();
                if (parent != null) parent.removeView(root);
                try { web.destroy(); } catch (Exception e) { }
                web = null;
                root = null;
                act.getWindow().clearFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
                act.setRequestedOrientation(prevOrientation);
                act.getWindow().getDecorView().setSystemUiVisibility(prevUi);
            }
        });
    }

    public static void pause() {
        if (act == null || web == null) return;
        act.runOnUiThread(new Runnable() {
            @Override
            public void run() {
                if (web == null) return;
                web.evaluateJavascript("window.__pause&&window.__pause()", null);
                web.onPause();
            }
        });
    }

    public static void resume() {
        if (act == null || web == null) return;
        act.runOnUiThread(new Runnable() {
            @Override
            public void run() {
                if (web == null) return;
                web.onResume();
                web.evaluateJavascript("window.__resume&&window.__resume()", null);
                hideSystemUi();
            }
        });
    }

    private static void exitCustomView() {
        if (customView == null) return;
        root.removeView(customView);
        customView = null;
        web.setVisibility(View.VISIBLE);
        if (customCallback != null) customCallback.onCustomViewHidden();
        customCallback = null;
        web.requestFocus();
        hideSystemUi();
    }

    private static void hideSystemUi() {
        if (act == null || Build.VERSION.SDK_INT < 19) return;
        act.getWindow().getDecorView().setSystemUiVisibility(
                View.SYSTEM_UI_FLAG_LAYOUT_STABLE
                | View.SYSTEM_UI_FLAG_LAYOUT_HIDE_NAVIGATION
                | View.SYSTEM_UI_FLAG_LAYOUT_FULLSCREEN
                | View.SYSTEM_UI_FLAG_HIDE_NAVIGATION
                | View.SYSTEM_UI_FLAG_FULLSCREEN
                | View.SYSTEM_UI_FLAG_IMMERSIVE_STICKY);
    }

    private static void handleBack() {
        if (customView != null) { exitCustomView(); return; }
        if (web == null) return;
        web.evaluateJavascript("(window.__back&&window.__back())?'1':'0'", new ValueCallback<String>() {
            @Override
            public void onReceiveValue(String v) {
                if (v == null || !v.contains("1")) close();      // nada que cerrar en la página: volver a MaxsFibra
            }
        });
    }

    /** Teclas del celular y del control remoto (igual que la app Cable Maxs). */
    private static final View.OnKeyListener KEYS = new View.OnKeyListener() {
        @Override
        public boolean onKey(View v, int code, KeyEvent event) {
            if (code == KeyEvent.KEYCODE_BACK) {
                if (event.getAction() == KeyEvent.ACTION_UP) handleBack();
                return true;
            }
            if (code == KeyEvent.KEYCODE_MEDIA_PAUSE || code == KeyEvent.KEYCODE_MEDIA_PLAY_PAUSE
                    || code == KeyEvent.KEYCODE_MEDIA_STOP || code == KeyEvent.KEYCODE_MEDIA_PLAY
                    || code == KeyEvent.KEYCODE_HEADSETHOOK) {
                return true;                                    // sin pausa
            }
            if (code == KeyEvent.KEYCODE_MEDIA_FAST_FORWARD || code == KeyEvent.KEYCODE_MEDIA_NEXT
                    || code == KeyEvent.KEYCODE_MENU || code == KeyEvent.KEYCODE_GUIDE) {
                if (event.getAction() == KeyEvent.ACTION_UP && web != null) {
                    web.evaluateJavascript("window.__openList&&window.__openList()", null);
                }
                return true;
            }
            if (code == KeyEvent.KEYCODE_CHANNEL_UP || code == KeyEvent.KEYCODE_CHANNEL_DOWN) {
                if (event.getAction() == KeyEvent.ACTION_DOWN && web != null) {
                    KeyEvent mapped = new KeyEvent(event.getDownTime(), event.getEventTime(), KeyEvent.ACTION_DOWN,
                            code == KeyEvent.KEYCODE_CHANNEL_UP ? KeyEvent.KEYCODE_PAGE_UP : KeyEvent.KEYCODE_PAGE_DOWN, 0);
                    web.dispatchKeyEvent(mapped);
                }
                return true;
            }
            return false;
        }
    };
}
