/// Public settings supplied by the launcher or static web host.
class SupabaseConfig {
  const SupabaseConfig._(this.url, this.publishableKey);

  final Uri url;
  final String publishableKey;

  static SupabaseConfig? parse(
    String rawUrl,
    String key, {
    required bool debug,
  }) {
    final url = Uri.tryParse(rawUrl);
    if (url == null ||
        url.host.isEmpty ||
        url.userInfo.isNotEmpty ||
        !key.startsWith('sb_publishable_')) {
      return null;
    }
    const localHosts = {'127.0.0.1', 'localhost', '::1', '10.0.2.2'};
    if (url.scheme == 'https' ||
        (debug && url.scheme == 'http' && localHosts.contains(url.host))) {
      return SupabaseConfig._(url, key);
    }
    return null;
  }
}
