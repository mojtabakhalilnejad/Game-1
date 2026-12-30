plugins {
    id("com.android.application")
    // The Flutter Gradle Plugin must be applied after the Android and Kotlin Gradle plugins.
    id("dev.flutter.flutter-gradle-plugin")
}

android {
    namespace = "ir.gameone.game_app"
    // Pinned here rather than taken from the Flutter plugin's defaults.
    compileSdk = 36
    buildToolsVersion = "36.0.0"
    ndkVersion = "28.2.13676358"

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }

    defaultConfig {
        applicationId = "ir.gameone.game_app"
        minSdk = 24
        targetSdk = 36
        // Uses the version code from pubspec.yaml. When using split APKs, 1000 * ABI_VERSION
        // is added automatically by Flutter. (https://developer.android.com/studio/build/configure-apk-splits#configure-APK-versions)
        // You can force using the value of versionCode by specifying the `-P force-version-code-ignoring-abi=true`
        // flag during build.
        versionCode = flutter.versionCode
        versionName = flutter.versionName
    }

    // Store libflutter.so and libapp.so compressed: the download is about half
    // as big. Android then unpacks them at install, so the installed app takes
    // more space (see app/README.md, "APK size"). CI alone sets
    // UNCOMPRESSED_NATIVE_LIBS=1, to build the baseline it compares against.
    packaging {
        jniLibs {
            useLegacyPackaging =
                providers.environmentVariable("UNCOMPRESSED_NATIVE_LIBS").orNull != "1"
        }
    }

    // One flavor per store. No flavor has a billing SDK: the first store version
    // sells nothing (tool/check_apk_billing.py, tool/check_apk_manifest.py).
    flavorDimensions += "store"
    productFlavors {
        create("mock") {
            dimension = "store"
            isDefault = true
            applicationIdSuffix = ".mock"
        }
        create("bazaar") {
            dimension = "store"
        }
        create("myket") {
            dimension = "store"
        }
    }

    buildTypes {
        release {
            // Throwaway debug key, for test builds only. A real signing key is
            // never put in this repository.
            signingConfig = signingConfigs.getByName("debug")
        }
    }
}

kotlin {
    compilerOptions {
        jvmTarget = org.jetbrains.kotlin.gradle.dsl.JvmTarget.JVM_17
    }
}

flutter {
    source = "../.."
}
