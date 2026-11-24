import 'package:flutter/foundation.dart';
import 'package:flutter/services.dart';
import 'package:http/http.dart' as http;
import 'package:material_ui/material_ui.dart';

import 'package:url_launcher/url_launcher.dart';

import 'config/supabase_config.dart';
import 'data/search_repository.dart';
import 'data/supabase_search_repository.dart';
import 'features/search/search_page.dart';

void main() {
  final config = SupabaseConfig.parse(
    const String.fromEnvironment('SUPABASE_URL'),
    const String.fromEnvironment('SUPABASE_PUBLISHABLE_KEY'),
    debug: kDebugMode,
  );
  runApp(
    DiscoveriApp(
      searchRepository: config != null
          ? SupabaseSearchRepository(
              client: http.Client(),
              baseUrl: config.url,
              publishableKey: config.publishableKey,
            )
          : null,
    ),
  );
}

class DiscoveriApp extends StatelessWidget {
  const DiscoveriApp({this.searchRepository, this.openLink = launchUrl, super.key});

  final Future<bool> Function(Uri) openLink;
  final SearchRepository? searchRepository;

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
        child: SearchPage(repository: searchRepository, openLink: openLink),
      ),
    );
  }
}
