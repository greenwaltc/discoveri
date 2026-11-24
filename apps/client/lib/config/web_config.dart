import 'dart:async';
import 'dart:convert';

import 'package:http/http.dart' as http;

import 'supabase_config.dart';

/// Read the public settings served alongside the web bundle.
Future<SupabaseConfig?> loadWebConfig(http.Client client, Uri page) async {
  try {
    final response = await client
        .get(page.resolve('config.json'))
        .timeout(const Duration(seconds: 3));
    if (response.statusCode != 200) return null;
    final Object? data = jsonDecode(utf8.decode(response.bodyBytes));
    return switch (data) {
      {
        'SUPABASE_URL': final String url,
        'SUPABASE_PUBLISHABLE_KEY': final String key,
      } =>
        SupabaseConfig.parse(url, key, debug: false),
      _ => null,
    };
  } on http.ClientException {
    return null;
  } on FormatException {
    return null;
  } on TimeoutException {
    return null;
  }
}
