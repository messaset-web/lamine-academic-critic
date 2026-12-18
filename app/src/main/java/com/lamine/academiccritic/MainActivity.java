package com.lamine.academiccritic;

import android.app.Activity;
import android.content.ActivityNotFoundException;
import android.content.ClipData;
import android.content.Intent;
import android.graphics.Color;
import android.net.Uri;
import android.os.Bundle;
import android.speech.tts.TextToSpeech;
import android.speech.tts.UtteranceProgressListener;
import android.webkit.CookieManager;
import android.webkit.JavascriptInterface;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceError;
import android.webkit.WebResourceRequest;
import android.webkit.WebSettings;
import android.webkit.ValueCallback;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.FrameLayout;
import android.widget.TextView;
import java.util.Locale;
import java.util.UUID;

public class MainActivity extends Activity {
    private static final String HOME = "https://lamine-academic-critic.onrender.com/";
    private WebView webView;
    private FrameLayout root;
    private TextView errorView;
    private TextToSpeech tts;
    private boolean ttsReady = false;
    private static final int FILE_CHOOSER_REQUEST_CODE = 1001;
    private ValueCallback<Uri[]> pendingFileChooser;

    private class NativeSpeechBridge {
        @JavascriptInterface
        public boolean isReady() { return ttsReady; }

        @JavascriptInterface
        public boolean speak(String text) {
            if (!ttsReady || tts == null || text == null || text.trim().isEmpty()) return false;
            runOnUiThread(() -> {
                if (tts != null && ttsReady) {
                    Bundle params = new Bundle();
                    tts.speak(text, TextToSpeech.QUEUE_FLUSH, params, "lamine-" + UUID.randomUUID());
                }
            });
            return true;
        }

        @JavascriptInterface
        public void stop() {
            runOnUiThread(() -> { if (tts != null) tts.stop(); });
        }
    }

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        getWindow().setStatusBarColor(Color.rgb(7, 59, 59));
        getWindow().setNavigationBarColor(Color.rgb(6, 44, 45));

        tts = new TextToSpeech(this, status -> {
            if (status == TextToSpeech.SUCCESS) {
                int languageStatus = tts.setLanguage(new Locale("ar"));
                ttsReady = languageStatus != TextToSpeech.LANG_MISSING_DATA
                        && languageStatus != TextToSpeech.LANG_NOT_SUPPORTED;
                tts.setSpeechRate(0.92f);
                tts.setOnUtteranceProgressListener(new UtteranceProgressListener() {
                    @Override public void onStart(String id) {}
                    @Override public void onDone(String id) {
                        runOnUiThread(() -> {
                            if (webView != null) webView.evaluateJavascript(
                                "if(window.onNativeTtsDone)window.onNativeTtsDone();", null);
                        });
                    }
                    @Override public void onError(String id) {
                        runOnUiThread(() -> {
                            if (webView != null) webView.evaluateJavascript(
                                "if(window.onNativeTtsError)window.onNativeTtsError();", null);
                        });
                    }
                });
            }
        });

        root = new FrameLayout(this);
        webView = new WebView(this);
        root.addView(webView, new FrameLayout.LayoutParams(
                FrameLayout.LayoutParams.MATCH_PARENT, FrameLayout.LayoutParams.MATCH_PARENT));

        errorView = new TextView(this);
        errorView.setText("تعذّر الاتصال بالمختبر. تحقق من الإنترنت ثم أعد المحاولة.");
        errorView.setTextColor(Color.WHITE);
        errorView.setTextSize(18);
        errorView.setTextDirection(android.view.View.TEXT_DIRECTION_RTL);
        errorView.setGravity(android.view.Gravity.CENTER);
        errorView.setPadding(32, 32, 32, 32);
        errorView.setBackgroundColor(Color.rgb(6, 44, 45));
        errorView.setVisibility(android.view.View.GONE);
        root.addView(errorView, new FrameLayout.LayoutParams(
                FrameLayout.LayoutParams.MATCH_PARENT, FrameLayout.LayoutParams.MATCH_PARENT));
        setContentView(root);

        WebSettings settings = webView.getSettings();
        settings.setJavaScriptEnabled(true);
        settings.setDomStorageEnabled(true);
        settings.setDatabaseEnabled(true);
        settings.setLoadWithOverviewMode(true);
        settings.setUseWideViewPort(true);
        settings.setMediaPlaybackRequiresUserGesture(true);
        settings.setAllowFileAccess(false);
        settings.setAllowContentAccess(true);
        CookieManager.getInstance().setAcceptCookie(true);
        CookieManager.getInstance().setAcceptThirdPartyCookies(webView, false);
        webView.addJavascriptInterface(new NativeSpeechBridge(), "AndroidTTS");

        webView.setWebChromeClient(new WebChromeClient() {
            @Override
            public boolean onShowFileChooser(WebView view, ValueCallback<Uri[]> callback,
                                             FileChooserParams params) {
                if (pendingFileChooser != null) pendingFileChooser.onReceiveValue(null);
                pendingFileChooser = callback;
                Intent intent;
                try {
                    intent = params.createIntent();
                } catch (Exception e) {
                    intent = fallbackPickerIntent();
                }
                try {
                    startActivityForResult(intent, FILE_CHOOSER_REQUEST_CODE);
                } catch (ActivityNotFoundException e) {
                    try {
                        startActivityForResult(Intent.createChooser(fallbackPickerIntent(),
                            "اختر ملف Word أو PDF"), FILE_CHOOSER_REQUEST_CODE);
                    } catch (ActivityNotFoundException second) {
                        pendingFileChooser.onReceiveValue(null);
                        pendingFileChooser = null;
                        android.widget.Toast.makeText(MainActivity.this,
                            "لا يوجد مدير ملفات متاح على الهاتف.",
                            android.widget.Toast.LENGTH_LONG).show();
                    }
                }
                return true;
            }
        });
        webView.setWebViewClient(new WebViewClient() {
            @Override public void onPageStarted(WebView view, String url, android.graphics.Bitmap favicon) {
                errorView.setVisibility(android.view.View.GONE);
            }
            @Override public void onPageFinished(WebView view, String url) {
                super.onPageFinished(view, url);
                if (url == null || !url.startsWith(HOME)) return;
                String nativeVoiceScript =
                    "(function(){"
                    + "var p=document.getElementById('voicePortrait'),h=document.getElementById('voiceHint');"
                    + "if(!p||p.dataset.nativeVoiceBound==='1')return;"
                    + "p.dataset.nativeVoiceBound='1';"
                    + "if(h)h.textContent='اضغط على الصورة للاستماع إلى التقرير النقدي';"
                    + "var chunks=[],i=0,active=false;"
                    + "function state(on,msg){active=on;p.setAttribute('aria-pressed',on?'true':'false');if(h)h.textContent=msg;}"
                    + "function next(){if(!active)return;if(i>=chunks.length){state(false,'انتهت قراءة التقرير. اضغط على الصورة لإعادتها.');return;}"
                    + "if(!window.AndroidTTS||!window.AndroidTTS.isReady()){state(false,'الصوت العربي غير جاهز. ثبّت صوتاً عربياً من إعدادات تحويل النص إلى كلام في الهاتف.');return;}"
                    + "if(!window.AndroidTTS.speak(chunks[i++]))state(false,'تعذر تشغيل الصوت. تحقق من إعدادات تحويل النص إلى كلام.');}"
                    + "window.onNativeTtsDone=next;"
                    + "window.onNativeTtsError=function(){state(false,'تعذر النطق. تحقق من توفر صوت عربي على الهاتف.');};"
                    + "p.addEventListener('click',function(){"
                    + "if(active){window.AndroidTTS.stop();chunks=[];i=0;state(false,'توقفت القراءة. اضغط على الصورة لإعادة القراءة.');return;}"
                    + "var r=document.getElementById('report'),t=r?(r.innerText||r.textContent||'').trim():'';"
                    + "if(!t){if(h)h.textContent='اعرض تقريراً نقدياً أولاً، ثم اضغط على الصورة.';return;}"
                    + "if(!window.AndroidTTS||!window.AndroidTTS.isReady()){if(h)h.textContent='الصوت العربي غير جاهز. ثبّت صوتاً عربياً من إعدادات الهاتف.';return;}"
                    + "t=t.replace(/\\\\s+/g,' ');chunks=[];while(t.length){var cut=Math.min(650,t.length);if(cut<t.length){var part=t.slice(0,cut),k=Math.max(part.lastIndexOf('。'),part.lastIndexOf('.'),part.lastIndexOf('؛'),part.lastIndexOf('،'),part.lastIndexOf(' '));if(k>180)cut=k+1;}chunks.push(t.slice(0,cut).trim());t=t.slice(cut).trim();}"
                    + "i=0;state(true,'يجري قراءة التقرير… اضغط على الصورة للإيقاف.');next();"
                    + "});"
                    + "})();";
                view.evaluateJavascript(nativeVoiceScript, null);
            }
            @Override public void onReceivedError(WebView view, WebResourceRequest request, WebResourceError error) {
                if (request.isForMainFrame()) errorView.setVisibility(android.view.View.VISIBLE);
            }
        });

        if (savedInstanceState != null) webView.restoreState(savedInstanceState);
        else webView.loadUrl(HOME);
    }

    private Intent fallbackPickerIntent() {
        Intent intent = new Intent(Intent.ACTION_GET_CONTENT);
        intent.addCategory(Intent.CATEGORY_OPENABLE);
        intent.setType("*/*");
        intent.putExtra(Intent.EXTRA_MIME_TYPES, new String[] {
            "application/pdf",
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
        });
        return intent;
    }

    @Override
    protected void onActivityResult(int requestCode, int resultCode, Intent data) {
        if (requestCode == FILE_CHOOSER_REQUEST_CODE) {
            Uri[] selected = null;
            if (resultCode == RESULT_OK && data != null) {
                ClipData clip = data.getClipData();
                if (clip != null && clip.getItemCount() > 0) {
                    selected = new Uri[clip.getItemCount()];
                    for (int i = 0; i < clip.getItemCount(); i++) {
                        selected[i] = clip.getItemAt(i).getUri();
                    }
                } else if (data.getData() != null) {
                    selected = new Uri[] { data.getData() };
                }
            }
            if (pendingFileChooser != null) {
                pendingFileChooser.onReceiveValue(selected);
                pendingFileChooser = null;
            }
            return;
        }
        super.onActivityResult(requestCode, resultCode, data);
    }

    @Override protected void onSaveInstanceState(Bundle outState) {
        webView.saveState(outState);
        super.onSaveInstanceState(outState);
    }

    @Override public void onBackPressed() {
        if (webView != null && webView.canGoBack()) webView.goBack();
        else super.onBackPressed();
    }

    @Override protected void onDestroy() {
        if (pendingFileChooser != null) { pendingFileChooser.onReceiveValue(null); pendingFileChooser = null; }
        if (tts != null) { tts.stop(); tts.shutdown(); tts = null; }
        if (webView != null) { webView.destroy(); webView = null; }
        super.onDestroy();
    }
}
