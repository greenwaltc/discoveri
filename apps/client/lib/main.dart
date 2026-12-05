import 'dart:convert';

import 'package:flutter/foundation.dart';
import 'package:flutter/services.dart';
import 'package:http/http.dart' as http;
import 'package:material_ui/material_ui.dart';
import 'package:url_launcher/url_launcher.dart';

import 'data/search_repository.dart';
import 'data/selection_inference_service.dart';
import 'data/supabase_search_repository.dart';
import 'data/supabase_selection_inference_service.dart';
import 'features/search/search_page.dart';

void main() {
  runApp(const DiscoveriApp());
}

class DiscoveriApp extends StatefulWidget {
  const DiscoveriApp({
    this.searchRepository,
    this.selectionInferenceService,
    this.openLink = launchUrl,
    super.key,
  });

  final Future<bool> Function(Uri) openLink;
  final SearchRepository? searchRepository;
  final SelectionInferenceService? selectionInferenceService;

  @override
  State<DiscoveriApp> createState() => _DiscoveriAppState();
}

class _DiscoveriAppState extends State<DiscoveriApp> {
  http.Client? _httpClient;
  http.Client get _sharedHttpClient => _httpClient ??= http.Client();

  late final _connection = _readConnection();
  late final _selectionInferenceService =
      widget.selectionInferenceService ?? _configureSelectionInference();
  late final _repository =
      widget.searchRepository ??
      SupabaseSearchRepository(
        client: _sharedHttpClient,
        baseUrl: _connection?.url,
        publishableKey: _connection?.key,
        log: _logSearch,
      );

  ({Uri url, String key})? _readConnection() {
    final supabaseUrl = Uri.tryParse(
      const String.fromEnvironment('SUPABASE_URL').trim(),
    );
    final supabasePublishableKey = const String.fromEnvironment(
      'SUPABASE_PUBLISHABLE_KEY',
    ).trim();
    if (supabaseUrl == null ||
        supabaseUrl.host.isEmpty ||
        supabaseUrl.userInfo.isNotEmpty ||
        supabaseUrl.hasQuery ||
        supabaseUrl.hasFragment ||
        !supabasePublishableKey.startsWith('sb_publishable_')) {
      return null;
    }
    const localSupabaseHosts = {'localhost', '127.0.0.1', '::1', '10.0.2.2'};
    if (supabaseUrl.scheme != 'https' &&
        !(supabaseUrl.scheme == 'http' &&
            localSupabaseHosts.contains(supabaseUrl.host))) {
      return null;
    }

    return (url: supabaseUrl, key: supabasePublishableKey);
  }

  SelectionInferenceService? _configureSelectionInference() {
    final connection = _connection;
    if (!kDebugMode || connection == null) return null;
    return SupabaseSelectionInferenceService(
      httpClient: _sharedHttpClient,
      supabaseUrl: connection.url,
      supabasePublishableKey: connection.key,
    );
  }

  @override
  void dispose() {
    _httpClient?.close();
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
        child: SearchPage(
          repository: _repository,
          openLink: widget.openLink,
          selectionInferenceService: _selectionInferenceService,
        ),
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
