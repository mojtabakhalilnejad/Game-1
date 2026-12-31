import java.util.Base64

plugins {
    id("com.android.application")
    // The Flutter Gradle Plugin must be applied after the Android and Kotlin Gradle plugins.
    id("dev.flutter.flutter-gradle-plugin")
}

// The commit of the build, kept in every APK's manifest for
// tool/check_apk_manifest.py and tool/sign_release.py. It is the value of
// --dart-define=GIT_SHA, which the Flutter tool hands to Gradle in the property
// "dart-defines" (base64, comma separated). Without a full SHA: "unknown".
val buildCommit: String =
    providers.gradleProperty("dart-defines").orNull.orEmpty()
        .split(",")
        .filter { it.isNotEmpty() }
        .map { String(Base64.getDecoder().decode(it), Charsets.UTF_8) }
        .lastOrNull { it.startsWith("GIT_SHA=") }
        ?.removePrefix("GIT_SHA=")
        ?.takeIf { it.matches(Regex("[0-9a-f]{40}")) }
        ?: "unknown"

// A private test build, with cases that are not published: only
// tool/private_cases.py --apk sets gameone.privateTest=true. Its mock APK has an
// id and a launcher label of its own, so that it installs next to the public
// mock app and no saved game has to be removed. No store flavor can be built
// with it.
val privateTestValue: String? = providers.gradleProperty("gameone.privateTest").orNull
if (privateTestValue != null && privateTestValue != "true") {
    throw GradleException("gameone.privateTest must be 'true' or not set")
}
val privateTest = privateTestValue == "true"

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
        manifestPlaceholders["buildCommit"] = buildCommit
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

    // Each flavor puts its own name in its manifest: bazaar and myket share the
    // applicationId, so nothing else in an APK tells them apart.
    // One flavor per store. No flavor has a billing SDK: the first store version
    // sells nothing (tool/check_apk_billing.py, tool/check_apk_manifest.py).
    flavorDimensions += "store"
    productFlavors {
        create("mock") {
            dimension = "store"
            isDefault = true
            applicationIdSuffix = ".mock"
            if (privateTest) applicationIdSuffix = ".mock.privatetest"
            manifestPlaceholders["storeFlavor"] = name
        }
        // The published id of the store flavors, one for both. The namespace and
        // the id of the test builds are not it.
        create("bazaar") {
            dimension = "store"
            applicationId = "ir.baazistudio.lastvisit"
            manifestPlaceholders["storeFlavor"] = name
        }
        create("myket") {
            dimension = "store"
            applicationId = "ir.baazistudio.lastvisit"
            manifestPlaceholders["storeFlavor"] = name
        }
    }

    // In place of the label of src/mock/res.
    if (privateTest) {
        sourceSets.getByName("mock").res.setSrcDirs(listOf("src/privatetest/res"))
    }

    buildTypes {
        release {
            // Throwaway debug key, for test builds only. A real signing key is
            // never put in this repository.
            signingConfig = signingConfigs.getByName("debug")
        }
    }
}

// Fails before anything runs if a task of another flavor is to run.
if (privateTest) {
    val others = android.productFlavors.names.filter { it != "mock" }
        .map { name -> name.replaceFirstChar { it.uppercase() } }
    val app = project
    gradle.taskGraph.whenReady {
        if (allTasks.any { task -> task.project == app && others.any { it in task.name } }) {
            throw GradleException("gameone.privateTest is for the mock flavor only")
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
