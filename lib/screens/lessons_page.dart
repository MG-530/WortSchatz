import 'package:flutter/material.dart';
import 'package:shared_preferences/shared_preferences.dart';
import '../widgets/header.dart';
import '../services/database_service.dart';
import '../services/settings_service.dart';
import '../models/word.dart';
import 'learn_session.dart';
import 'article_quiz.dart';

class LessonsPage extends StatefulWidget {
  const LessonsPage({super.key});
  @override
  State<LessonsPage> createState() => _LessonsState();
}

class _LessonsState extends State<LessonsPage> {
  List<Word> w = [];
  String level = 'A1';

  @override
  void initState() {
    super.initState();
    load();
  }

  Future<void> load() async {
    final p = await SharedPreferences.getInstance();
    if (mounted) {
      setState(() => level = p.getString('level') ?? 'A1');
    }
    w = await VocabularyDb.instance.all(level: level);
    if (mounted) setState(() {});
  }

  /// Only levels with bundled content can be selected. B1/B2 are shown
  /// disabled ("به‌زودی") so users can't switch to an empty level.
  static const availableLevels = ['A1', 'A2', 'B1'];

  Future<void> changeLevel(String v) async {
    if (!availableLevels.contains(v)) {
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
            const SnackBar(content: Text('این سطح به‌زودی اضافه می‌شود')));
      }
      return;
    }
    // Route through AppSettings so the global revision bumps and
    // every tab refreshes immediately.
    await AppSettings.setString('level', v);
    setState(() => level = v);
    w = await VocabularyDb.instance.all(level: level);
    if (mounted) setState(() {});
  }

  int count(int l) => w.where((x) => x.lessons.contains(l)).length;

  Future<void> addScope(String title,
      {int? lesson, String? levelFilter}) async {
    // Capture before async gaps (avoids BuildContext across awaits).
    final messenger = ScaffoldMessenger.of(context);
    // Load fresh data to ensure we have the latest box status
    final freshWords =
        await VocabularyDb.instance.all(level: levelFilter ?? level);

    final wordsToAdd = freshWords.where((x) {
      if (lesson != null && !x.lessons.contains(lesson)) return false;
      if (levelFilter != null && x.level != levelFilter) return false;
      // Entry into Leitner is ONLY box -1 (unenrolled) → box 0.
      // Words already enrolled (box >= 0, including box 0 itself and
      // higher boxes with real progress) are NEVER re-added, rescheduled
      // or moved here — re-pressing add leaves them exactly as they are.
      return x.box < 0;
    }).toList();

    final alreadyIn = freshWords.where((x) {
      if (lesson != null && !x.lessons.contains(lesson)) return false;
      if (levelFilter != null && x.level != levelFilter) return false;
      return x.box >= 0;
    }).length;

    if (wordsToAdd.isEmpty) {
      messenger.showSnackBar(
          const SnackBar(content: Text('همه واژه‌ها قبلاً در لایتنر هستند')));
      return;
    }

    // New words enter at box 0 (the Leitner entry point) with no
    // schedule, so they are reviewable immediately; the first real
    // review promotes them to box 1. Enrolled words are never touched.
    final batch = VocabularyDb.instance.batch();
    for (final word in wordsToAdd) {
      batch.update('words', {'box': 0, 'next_review': null},
          where: 'id = ?', whereArgs: [word.id]);
    }
    await batch.commit(noResult: true);

    if (mounted) {
      messenger.showSnackBar(SnackBar(
          content: Text(alreadyIn == 0
              ? '${wordsToAdd.length} واژه از $title به لایتنر اضافه شد'
              : '${wordsToAdd.length} واژه اضافه شد ($alreadyIn واژه قبلاً در لایتنر بود و دست نخورد)')));
      load();
    }
  }

  /// Remove a lesson's unreviewed words from the Leitner. Only box 0
  /// (added but never graded) is touched — anything with real progress
  /// in boxes 1..5 stays exactly as it is.
  Future<void> removeUnreviewed(int l) async {
    final messenger = ScaffoldMessenger.of(context);
    final fresh = await VocabularyDb.instance.all(level: level);
    final ids = fresh
        .where((x) => x.lessons.contains(l) && x.box == 0)
        .map((x) => x.id)
        .toList();
    if (ids.isEmpty) {
      messenger.showSnackBar(
          const SnackBar(content: Text('واژه‌ای در باکس صفر این درس نیست')));
      return;
    }
    final code = Word.lessonCode(level, l);
    if (!mounted) return;
    final ok = await showDialog<bool>(
        context: context,
        builder: (d) => AlertDialog(
                title: Text('حذف مرورنشده‌های درس $code'),
                content: Text(
                    '${ids.length} واژه که هنوز مرور نشده‌اند از لایتنر خارج می‌شوند. '
                    'واژه‌های مرورشده (باکس ۱ تا ۵) دست نمی‌خورند. ادامه می‌دهید؟'),
                actions: [
                  TextButton(
                      onPressed: () => Navigator.pop(d, false),
                      child: const Text('انصراف')),
                  FilledButton(
                      onPressed: () => Navigator.pop(d, true),
                      child: const Text('حذف'))
                ]));
    if (ok != true) return;
    await VocabularyDb.instance.unenrollNew(ids);
    if (mounted) {
      messenger.showSnackBar(
          SnackBar(content: Text('${ids.length} واژه از لایتنر خارج شد')));
      load();
    }
  }

  List<int> get lessonNumbers {
    final set = <int>{};
    for (final x in w) {
      set.addAll(x.lessons);
    }
    final list = set.toList()..sort();
    return list;
  }

  /// Lesson numbers are stored normalized as 1..12 for every level
  /// (the old 101..112 A2 offset is migrated away on boot).
  /// Kept as a safety net for any unmigrated row.
  int displayNum(int l) => l > 100 ? l - 100 : l;

  String get coverAsset => switch (level) {
        'A2' => 'assets/starten_wir_a2_cover.jpg',
        'B1' => 'assets/starten_wir_b1_cover.jpg',
        _ => 'assets/starten_wir_a1_cover.jpg',
      };

  Widget bookHeader() => Padding(
      padding: const EdgeInsets.fromLTRB(20, 20, 20, 8),
      child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
        ClipRRect(
            borderRadius: BorderRadius.circular(16),
            child: Image.asset(coverAsset,
                key: ValueKey(coverAsset),
                width: 94,
                height: 132,
                fit: BoxFit.cover,
                errorBuilder: (_, __, ___) => Container(
                    width: 94,
                    height: 132,
                    color: const Color(0xff102a43),
                    child: const Column(
                        mainAxisAlignment: MainAxisAlignment.center,
                        children: [
                          Icon(Icons.menu_book, color: Colors.white, size: 40),
                          SizedBox(height: 8),
                          Text('Starten Wir',
                              style: TextStyle(
                                  color: Colors.white,
                                  fontWeight: FontWeight.bold))
                        ])))),
        const SizedBox(width: 16),
        Expanded(
            child:
                Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Text('Starten Wir $level',
              style:
                  const TextStyle(fontSize: 25, fontWeight: FontWeight.w800)),
          const Text('Deutsch als Fremdsprache',
              style: TextStyle(color: Colors.grey)),
          const SizedBox(height: 8),
          DropdownButtonFormField<String>(
              // Keyed by level: initialValue only applies on first build,
              // so a fresh field is needed whenever the level changes.
              key: ValueKey('level-$level'),
              initialValue: level,
              decoration: const InputDecoration(labelText: 'سطح'),
              items: const [
                DropdownMenuItem(value: 'A1', child: Text('A1 — فعال')),
                DropdownMenuItem(value: 'A2', child: Text('A2 — فعال')),
                DropdownMenuItem(value: 'B1', child: Text('B1 — فعال')),
                DropdownMenuItem(
                    value: 'B2', enabled: false, child: Text('B2 — به‌زودی'))
              ],
              onChanged: (v) {
                if (v != null && v != level) changeLevel(v);
              })
        ]))
      ]));

  Widget lessonRow(int l) {
    final d = displayNum(l);
    final code = Word.lessonCode(level, l);
    return Padding(
        padding: const EdgeInsets.symmetric(horizontal: 20, vertical: 4),
        child: Card(
            child: ListTile(
                leading: const Icon(Icons.chevron_right),
                title: Text('$code — Lektion $d',
                    style: const TextStyle(fontWeight: FontWeight.bold)),
                subtitle: Text('${count(l)} واژه'),
                trailing: Row(mainAxisSize: MainAxisSize.min, children: [
                  IconButton(
                      tooltip: 'افزودن به لایتنر',
                      icon: const Icon(Icons.add_task),
                      onPressed: () =>
                          addScope('درس $code', lesson: l, levelFilter: level)),
                  IconButton(
                      tooltip: 'کوئیز آرتیکل این درس',
                      icon: const Icon(Icons.quiz_outlined),
                      onPressed: () => Navigator.push(
                          context,
                          MaterialPageRoute(
                              builder: (_) =>
                                  ArticleQuizPage(level: level, lesson: l)))),
                  PopupMenuButton<String>(
                      tooltip: 'گزینه‌های درس',
                      icon: const Icon(Icons.more_vert),
                      onSelected: (v) {
                        if (v == 'remove') removeUnreviewed(l);
                      },
                      itemBuilder: (_) => [
                            const PopupMenuItem(
                                value: 'remove',
                                child: Text('حذف مرورنشده‌های این درس')),
                          ]),
                ]),
                onTap: () => Navigator.push(
                        context,
                        MaterialPageRoute(
                            builder: (_) => LearnSession(
                                words: w
                                    .where((x) =>
                                        x.lessons.contains(l) &&
                                        x.level == level)
                                    .toList(),
                                title: 'درس $code'))).then((_) {
                      // Grading inside the session may have changed boxes.
                      if (mounted) load();
                    }))));
  }

  @override
  Widget build(BuildContext c) {
    final lessons = lessonNumbers;
    return SafeArea(
        child: ListView(children: [
      bookHeader(),
      Padding(
          padding: const EdgeInsets.symmetric(horizontal: 20, vertical: 10),
          child: FilledButton.icon(
              onPressed: w.isEmpty
                  ? null
                  : () => addScope('کل کتاب Starten Wir $level',
                      levelFilter: level),
              icon: const Icon(Icons.add_task),
              label: Text('افزودن کل کتاب به لایتنر ($level)'))),
      Padding(
          padding: const EdgeInsets.symmetric(horizontal: 20),
          child: SizedBox(
              width: double.infinity,
              child: OutlinedButton.icon(
                  onPressed: w.isEmpty
                      ? null
                      : () => Navigator.push(
                          context,
                          MaterialPageRoute(
                              builder: (_) => ArticleQuizPage(level: level))),
                  icon: const Icon(Icons.quiz_outlined),
                  label: const Text('کوئیز آرتیکل')))),
      const Header('درس‌ها', subtitle: 'درس را انتخاب کن و یادگیری را شروع کن'),
      if (lessons.isEmpty)
        const Padding(
            padding: EdgeInsets.all(20),
            child: Center(child: Text('برای این سطح درسی یافت نشد'))),
      for (final l in lessons) lessonRow(l)
    ]));
  }
}
