# Android APK build

This branch contains a separate Android WebView wrapper for the existing hosted LAMINE ACADEMIC CRITIC site.

- App label: LAMINE ACADEMIC CRITIC
- Package: com.lamine.academiccritic
- Website: https://lamine-academic-critic.onrender.com/
- Build: GitHub Actions workflow `.github/workflows/build-android-apk.yml`
- Output: `app/build/outputs/apk/debug/app-debug.apk`

The APK is a debug-signed installable build for direct testing. It requires an internet connection for the hosted analysis service. This branch does not modify the production `main` branch or trigger a Render deployment.
