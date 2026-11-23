import 'package:flutter/services.dart';
import 'package:material_ui/material_ui.dart';

import 'features/search/search_page.dart';

void main() {
  runApp(const DiscoveriApp());
}

class DiscoveriApp extends StatelessWidget {
  const DiscoveriApp({super.key});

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
          onSurface: Color(0xFFF2F3E9),
          onSurfaceVariant: Color(0xFFB7BDAE),
          outline: Color(0xFF777F70),
        ),
      ),
      home: const AnnotatedRegion<SystemUiOverlayStyle>(
        value: SystemUiOverlayStyle.light,
        child: SearchPage(),
      ),
    );
  }
}
