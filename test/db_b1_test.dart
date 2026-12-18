import 'dart:convert';
import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:path/path.dart' as pth;
import 'package:shared_preferences/shared_preferences.dart';
import 'package:sqflite_common_ffi/sqflite_ffi.dart';
import 'package:starten_wir_a1/services/database_service.dart';

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  test('fresh init seeds all levels', () async {
    sqfliteFfiInit();
    databaseFactory = databaseFactoryFfi;
    final dir = Directory.systemTemp.createTempSync('ws_db');
    databaseFactory.setDatabasesPath(dir.path);
    SharedPreferences.setMockInitialValues({});
    await VocabularyDb.instance.init();
    final a1 = await VocabularyDb.instance.all(level: 'A1');
    final a2 = await VocabularyDb.instance.all(level: 'A2');
    final b1 = await VocabularyDb.instance.all(level: 'B1');
    expect(a1.length, 1711);
    expect(a2.length, 1601);
    expect(b1.length, 2273);
    final lesson1 = await VocabularyDb.instance.all(level: 'B1', lesson: 1);
    expect(lesson1.length, 189);
  });

  test('upgrade from A1+A2 db appends B1', () async {
    sqfliteFfiInit();
    databaseFactory = databaseFactoryFfi;
    final dir = Directory.systemTemp.createTempSync('ws_db2');
    final dbPath = pth.join(dir.path, 'starten_wir_a1.db');
    final raw = jsonDecode(File('assets/vocab_merged.json').readAsStringSync())
        as List;
    final a12 = raw.where((x) => (x as Map)['level'] != 'B1').toList();
    expect(a12.length, 3312);
    final db = await databaseFactory.openDatabase(dbPath,
        options: OpenDatabaseOptions(version: 4, onCreate: (db, v) async {
      await db.execute(
          'CREATE TABLE words(id INTEGER PRIMARY KEY, german TEXT, display TEXT, article TEXT, persian TEXT, english TEXT, pronunciation TEXT, word_type TEXT, gender TEXT, level TEXT, lessons TEXT, box INTEGER DEFAULT 0, next_review TEXT, starred INTEGER DEFAULT 0)');
    }));
    final batch = db.batch();
    for (var i = 0; i < a12.length; i++) {
      final x = a12[i] as Map<String, dynamic>;
      batch.insert('words', {
        'id': i + 1,
        'german': x['german'] ?? '',
        'display': x['display'] ?? '',
        'article': x['article'] ?? '',
        'persian': x['persian'] ?? '',
        'english': x['english'] ?? '',
        'pronunciation': x['pronunciation'] ?? '',
        'word_type': x['word_type'] ?? 'other',
        'gender': x['gender'] ?? '',
        'level': x['level'] ?? 'A1',
        'lessons': (x['lessons'] as List? ?? []).join(','),
        'box': -1,
        'next_review': null,
      });
    }
    await batch.commit(noResult: true);
    await db.close();
    // Simulate an install from the previous A1+A2 build: counts match,
    // metadata version is current, only the new assetsVersion is absent.
    SharedPreferences.setMockInitialValues({
      'vocabAssetCount': a12.length,
      'vocabMetaVersion': 2,
    });
    databaseFactory.setDatabasesPath(dir.path);
    await VocabularyDb.instance.init();
    final a1 = await VocabularyDb.instance.all(level: 'A1');
    final a2 = await VocabularyDb.instance.all(level: 'A2');
    final b1 = await VocabularyDb.instance.all(level: 'B1');
    expect(a1.length, 1711);
    expect(a2.length, 1601);
    expect(b1.length, 2273);
  });
}
