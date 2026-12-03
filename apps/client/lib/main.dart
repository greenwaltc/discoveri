import 'dart:convert';

import 'package:flutter/foundation.dart';
import 'package:flutter/services.dart';
import 'package:http/http.dart' as http;
import 'package:material_ui/material_ui.dart';
import 'package:url_launcher/url_launcher.dart';

import 'data/search_proxy.dart';
import 'data/search_repository.dart';
import 'data/spotify_search_provider.dart';
import 'data/text_search_ranker.dart';
import 'features/search/search_page.dart';

void main() {
  runApp(const DiscoveriApp());
}

class DiscoveriApp extends StatefulWidget {
  const DiscoveriApp({
    this.searchRepository,
    this.openLink = launchUrl,
    super.key,
  });

  final Future<bool> Function(Uri) openLink;
  final SearchRepository? searchRepository;

  @override
  State<DiscoveriApp> createState() => _DiscoveriAppState();
}

class _DiscoveriAppState extends State<DiscoveriApp> {
  late final _client = widget.searchRepository == null ? http.Client() : null;
  late final _repository =
      widget.searchRepository ??
      SearchProxy(
        SpotifySearchProvider(
          _client!,
          clientId: const String.fromEnvironment('SPOTIFY_CLIENT_ID'),
          clientSecret: const String.fromEnvironment('SPOTIFY_CLIENT_SECRET'),
        ),
        const TextSearchRanker(),
        log: _logSearch,
      );

  @override
  void dispose() {
    _client?.close();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    return MaterialApp(
      title: 'Discoveri',
      debugShowCheckedModeBanner: false,
      theme: ThemeData(
        colorScheme: const ColorScheme.dark(
          primary: Color(0xFFD9F779),
          onPrimary: Color(0xFF222A12),
          surface: Color(0xFF141712),
          surfaceContainer: Color(0xFF20251C),
          onSurface: Color(0xFFF2F3E9),
          onSurfaceVariant: Color(0xFFB7BDAE),
          outline: Color(0xFF777F70),
        ),
      ),
      home: AnnotatedRegion<SystemUiOverlayStyle>(
        value: SystemUiOverlayStyle.light,
        child: SearchPage(repository: _repository, openLink: widget.openLink),
      ),
    );
  }
}

void _logSearch(
  String severity,
  String message,
  Map<String, Object> attributes,
) {
  debugPrintSynchronously(
    jsonEncode({
      'timestamp': DateTime.now().toUtc().toIso8601String(),
      'severity': severity,
      'event_name': 'search.request.completed',
      'message': message,
      'resource': {
        'service.name': 'discoveri-client',
        'deployment.environment.name': const String.fromEnvironment(
          'DEPLOYMENT_ENVIRONMENT',
          defaultValue: 'development',
        ),
      },
      'attributes': attributes,
    }),
  );
}
