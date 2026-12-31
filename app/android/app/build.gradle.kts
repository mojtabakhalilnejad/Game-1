import java.security.MessageDigest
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
    // adtest is no store: a test build with a real ad SDK (ADR 0004). Only it
    // has that SDK (tool/check_apk_ads.py).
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
        create("adtest") {
            dimension = "store"
            applicationIdSuffix = ".adtest"
            proguardFile("src/adtest/proguard-rules.pro")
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

// The ad SDK, in the adtest flavor only, pinned by its bytes: every module that
// flavor has and mock has not, at that version or with that SHA-256. A new or
// changed module fails the build of adtest. okhttp (with okio) is Adivery's
// HTTP client and sentry its crash reporter; the newer coroutines and
// kotlin-stdlib-jdk7/8 come with them.
dependencies {
    "adtestImplementation"("com.adivery:sdk:4.10.1")
    // src/testAdtest: the plain Kotlin of the ad test build, on the JVM.
    testImplementation("junit:junit:4.13.2")
}

val adSdkPins: Map<String, String> = mapOf(
    "com.adivery:sdk:4.10.1" to
        "61b4ac1cc21b6c6d04ec8c1d1a5f253e06654b5176d5f8eee6743e9233aad57f",
    "com.squareup.okhttp3:okhttp:4.12.0" to
        "b1050081b14bb7a3a7e55a4d3ef01b5dcfabc453b4573a4fc019767191d5f4e0",
    "com.squareup.okio:okio-jvm:3.6.0" to
        "67543f0736fc422ae927ed0e504b98bc5e269fda0d3500579337cb713da28412",
    "io.sentry:sentry:8.7.0" to
        "751dc0dad19ef0e35d9a3f99d44c74dddbc478410cd1c6fca5e981060f3ed6c4",
    "org.jetbrains.kotlin:kotlin-stdlib-jdk7:1.9.10" to
        "ac6361bf9ad1ed382c2103d9712c47cdec166232b4903ed596e8876b0681c9b7",
    "org.jetbrains.kotlin:kotlin-stdlib-jdk8:1.9.10" to
        "a4c74d94d64ce1abe53760fe0389dd941f6fc558d0dab35e47c085a11ec80f28",
    "org.jetbrains.kotlinx:kotlinx-coroutines-android:1.10.1" to
        "bc5e60e0e61842558dd19c52bdd24882d40b001e6b1beaea9c4120af7b95ba1c",
    "org.jetbrains.kotlinx:kotlinx-coroutines-core-jvm:1.10.1" to
        "069c5988633230e074ec0d39321ec3cdaa4547c49e90ba936c63d8fc91c8c00d",
)

val verifyAdTestSdk by tasks.registering {
    doLast {
        fun classpath(name: String) = configurations.getByName("${name}ReleaseRuntimeClasspath")
        fun modules(name: String) = classpath(name).incoming.resolutionResult.allComponents
            .mapNotNull { it.id as? ModuleComponentIdentifier }
            .map { "${it.group}:${it.module}:${it.version}" }
            .toSet()
        val added = modules("adtest") - modules("mock")
        val artifactType = Attribute.of("artifactType", String::class.java)
        // "aar" last: for an AAR it wins over the classes jar inside it.
        val found = listOf("jar", "aar").flatMap { type ->
            classpath("adtest").incoming.artifactView {
                attributes { attribute(artifactType, type) }
                componentFilter { it is ModuleComponentIdentifier && it.displayName in added }
            }.artifacts.artifacts
        }.associate { artifact ->
            val digest = MessageDigest.getInstance("SHA-256")
                .digest(artifact.file.readBytes())
            artifact.id.componentIdentifier.displayName to
                digest.joinToString("") { "%02x".format(it) }
        }
        if (found != adSdkPins) {
            val lines = (found.keys + adSdkPins.keys).sorted()
                .filter { found[it] != adSdkPins[it] }
                .joinToString("\n") { "  $it: pinned ${adSdkPins[it]}, found ${found[it]}" }
            throw GradleException("the ad SDK is not what is pinned:\n$lines")
        }
        logger.lifecycle("ad SDK: ${found.size} pinned files verified")
    }
}

tasks.configureEach {
    // Not preAdtest*Build: a mock build runs that one too.
    if (name.startsWith("checkAdtest") && name.endsWith("DuplicateClasses")) {
        dependsOn(verifyAdTestSdk)
    }
}
