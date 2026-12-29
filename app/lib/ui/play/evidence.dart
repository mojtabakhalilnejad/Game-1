/// Collected evidence: the list, one piece in full and its picture.
library;

import 'dart:async';

import 'package:detective_engine/detective_engine.dart';
import 'package:material_ui/material_ui.dart';

import '../components/app_bars.dart';
import '../components/cards.dart';
import '../components/message_bubble.dart';
import '../components/states.dart';
import '../content_text.dart';
import '../session/case_bundle.dart';
import '../strings.dart';
import '../theme/theme.dart';
import 'case_view.dart';

/// The schema's evidence kinds.
IconData evidenceIcon(String? kind) => switch (kind) {
  'photo' => Icons.photo_outlined,
  'message' => Icons.sms_outlined,
  'log' => Icons.list_alt,
  'recording' => Icons.mic_none,
  'document' => Icons.description_outlined,
  _ => Icons.category_outlined,
};

String evidenceKindLabel(String? kind) => switch (kind) {
  'photo' => Strings.kindPhoto,
  'message' => Strings.kindMessage,
  'log' => Strings.kindLog,
  'recording' => Strings.kindRecording,
  'document' => Strings.kindDocument,
  _ => Strings.kindObject,
};

/// What was collected, the newest first and marked.
class EvidenceList extends StatelessWidget {
  const EvidenceList({super.key, required this.view});

  final CaseView view;

  @override
  Widget build(BuildContext context) {
    final bundle = view.session.bundle;
    final ids = view.session.state.game?.state.evidence.reversed.toList() ?? [];
    if (ids.isEmpty) {
      return const EmptyState(
        icon: Icons.folder_outlined,
        title: Strings.noEvidenceTitle,
        message: Strings.noEvidenceMessage,
      );
    }
    return ListView.separated(
      padding: const EdgeInsets.all(Spacing.lg),
      itemCount: ids.length,
      separatorBuilder: (_, _) => const SizedBox(height: Spacing.sm),
      itemBuilder: (context, i) {
        final evidence = bundle.scenario.evidence[ids[i]];
        return EvidenceCard(
          title: bundle.text(evidence?.titleKey),
          detail: evidenceKindLabel(evidence?.kind),
          icon: evidenceIcon(evidence?.kind),
          badge: i == 0 ? Strings.newEvidence : null,
          onTap: () => openEvidence(context, view, ids[i]),
        );
      },
    );
  }
}

/// The list as a screen of its own, to look things up while solving.
class EvidenceScreen extends StatelessWidget {
  const EvidenceScreen({super.key, required this.view});

  final CaseView view;

  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: const GameAppBar(title: Strings.navEvidence),
    body: SafeArea(child: EvidenceList(view: view)),
  );
}

void openEvidence(BuildContext context, CaseView view, String id) {
  if (!isOnTop(context)) return;
  final bundle = view.session.bundle;
  unawaited(
    Navigator.of(context).push(
      MaterialPageRoute<void>(
        builder: (_) => Scaffold(
          appBar: GameAppBar(
            title: bundle.text(bundle.scenario.evidence[id]?.titleKey),
          ),
          body: SafeArea(
            child: SingleChildScrollView(
              padding: const EdgeInsets.all(Spacing.lg),
              child: EvidenceContent(bundle: bundle, id: id),
            ),
          ),
        ),
      ),
    ),
  );
}

/// One piece of evidence in full, drawn by its kind.
class EvidenceContent extends StatelessWidget {
  const EvidenceContent({super.key, required this.bundle, required this.id});

  final CaseBundle bundle;
  final String id;

  @override
  Widget build(BuildContext context) {
    final Evidence? evidence = bundle.scenario.evidence[id];
    final asset = evidence?.asset;
    final media = asset == null ? null : bundle.media(asset);
    final title = bundle.text(evidence?.titleKey);
    final body = bundle.text(evidence?.bodyKey);
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      spacing: Spacing.md,
      children: [
        if (media != null)
          if (media.kind == 'image')
            EvidencePicture(media: media, title: title)
          else
            // There is no player yet, so a bundled sound is unavailable too.
            MediaPlaceholder(
              icon: Icons.volume_off_outlined,
              label: Strings.soundUnavailable,
              alt: media.alt,
            ),
        switch (evidence?.kind) {
          'document' || 'object' => DocumentCard(title: title, body: body),
          'photo' => _Lines(body),
          _ => Container(
            padding: const EdgeInsets.all(Spacing.md),
            decoration: BoxDecoration(
              color: AppColors.surface,
              border: Border.all(color: AppColors.outline),
              borderRadius: BorderRadius.circular(Radii.md),
            ),
            child: _Lines(body),
          ),
        },
      ],
    );
  }
}

class _Lines extends StatelessWidget {
  const _Lines(this.text);

  final String text;

  @override
  Widget build(BuildContext context) => Column(
    crossAxisAlignment: CrossAxisAlignment.stretch,
    spacing: Spacing.sm,
    children: [for (final line in text.split('\n')) ContentText(line)],
  );
}

/// A picture that opens full screen to be zoomed, or a placeholder that says
/// what it shows.
class EvidencePicture extends StatelessWidget {
  const EvidencePicture({super.key, required this.media, required this.title});

  final CaseMedia media;
  final String title;

  Widget get _placeholder => MediaPlaceholder(
    icon: Icons.image_outlined,
    label: Strings.imageUnavailable,
    alt: media.alt,
  );

  @override
  Widget build(BuildContext context) {
    final key = media.assetKey;
    if (key == null) return _placeholder;
    void open() => openPicture(context, key, media.alt, title);
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Semantics(
          image: true,
          label: media.alt,
          child: GestureDetector(
            onTap: open,
            excludeFromSemantics: true,
            child: SizedBox(
              height: 200,
              child: Picture(
                image: decodedFor(
                  context,
                  AssetImage(key),
                  Size(MediaQuery.sizeOf(context).width, 200),
                ),
                fallback: SingleChildScrollView(child: _placeholder),
              ),
            ),
          ),
        ),
        TextButton.icon(
          onPressed: open,
          icon: const Icon(Icons.zoom_in),
          label: const Text(Strings.enlarge),
        ),
      ],
    );
  }
}

/// The bundled picture [key] full screen.
void openPicture(
  BuildContext context,
  String key,
  String description,
  String title,
) {
  if (!isOnTop(context)) return;
  // The whole picture, so that zooming has every pixel; the cap only bounds
  // the memory an oversized file would take.
  final image = ResizeImage(
    AssetImage(key),
    width: _zoomPixels,
    height: _zoomPixels,
    policy: ResizeImagePolicy.fit,
  );
  unawaited(
    Navigator.of(context).push(
      MaterialPageRoute<void>(
        builder: (_) =>
            PictureScreen(image: image, description: description, title: title),
      ),
    ),
  );
}

const _zoomPixels = 1280;

/// Pinch to zoom; buttons do the same for those who cannot.
class PictureScreen extends StatefulWidget {
  const PictureScreen({
    super.key,
    required this.image,
    required this.description,
    required this.title,
  });

  final ImageProvider image;
  final String description;
  final String title;

  @override
  State<PictureScreen> createState() => _PictureScreenState();
}

class _PictureScreenState extends State<PictureScreen> {
  static const _max = 5.0;
  final _transform = TransformationController();
  Size _size = Size.zero;

  @override
  void dispose() {
    _transform.dispose();
    super.dispose();
  }

  /// Around the middle of the screen.
  void _zoom(double factor) {
    final scale = _transform.value.getMaxScaleOnAxis();
    final next = (scale * factor).clamp(1.0, _max);
    final centre = _size.center(Offset.zero);
    final scene = _transform.toScene(centre);
    final offset = next == 1 ? Offset.zero : centre - scene * next;
    _transform.value = Matrix4.identity()
      ..translateByDouble(offset.dx, offset.dy, 0, 1)
      ..scaleByDouble(next, next, 1, 1);
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: GameAppBar(
        title: widget.title,
        actions: [
          IconButton(
            tooltip: Strings.zoomOut,
            onPressed: () => _zoom(0.5),
            icon: const Icon(Icons.zoom_out),
          ),
          IconButton(
            tooltip: Strings.zoomIn,
            onPressed: () => _zoom(2),
            icon: const Icon(Icons.zoom_in),
          ),
        ],
      ),
      body: SafeArea(
        child: LayoutBuilder(
          builder: (context, constraints) {
            _size = constraints.biggest;
            return Semantics(
              image: true,
              label: widget.description,
              child: InteractiveViewer(
                transformationController: _transform,
                maxScale: _max,
                child: SizedBox.fromSize(
                  size: _size,
                  child: Picture(
                    image: widget.image,
                    fallback: const Center(
                      child: Text(Strings.imageUnavailable),
                    ),
                  ),
                ),
              ),
            );
          },
        ),
      ),
    );
  }
}
