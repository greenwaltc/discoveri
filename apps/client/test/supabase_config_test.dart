import 'package:discoveri/config/supabase_config.dart';
import 'package:discoveri/config/web_config.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

void main() {
  const key = 'sb_publishable_fixture';
  test('release builds accept a configured HTTPS endpoint and public key', () {
    const url = 'https://project.example';
    expect(SupabaseConfig.parse(url, key, debug: false)?.url, Uri.parse(url));
    expect(SupabaseConfig.parse(url, '', debug: false), isNull);
    expect(SupabaseConfig.parse('', key, debug: false), isNull);
    expect(
      SupabaseConfig.parse('https://user@project.example', key, debug: false),
      isNull,
    );
  });

  test('HTTP development endpoints are scoped to local debug builds', () {
    const url = 'http://10.0.2.2:54321';
    expect(SupabaseConfig.parse(url, key, debug: true), isNotNull);
    expect(SupabaseConfig.parse(url, key, debug: false), isNull);
    expect(
      SupabaseConfig.parse('http://project.example', key, debug: true),
      isNull,
    );
  });

  test('host settings follow the deployed web directory', () async {
    final client = MockClient((request) async {
      expect(
        request.url.toString(),
        'https://site.example/discoveri/config.json',
      );
      return http.Response(
        '{"SUPABASE_URL":"https://project.example","SUPABASE_PUBLISHABLE_KEY":"sb_publishable_fixture"}',
        200,
      );
    });
    addTearDown(client.close);
    final config = await loadWebConfig(
      client,
      Uri.parse('https://site.example/discoveri/'),
    );
    expect(config?.url.host, 'project.example');
  });

  test('an unconfigured web host leaves search unavailable', () async {
    for (final body in ['{}', '<html>Not found</html>']) {
      final client = MockClient((_) async => http.Response(body, 200));
      addTearDown(client.close);
      expect(
        await loadWebConfig(client, Uri.parse('https://site.example/')),
        isNull,
      );
    }
  });
}
