import 'dart:io';

import 'package:aryabhangy_compare/services/export_name.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:path/path.dart' as p;

void main() {
  test('suggested name is the branch and the date range', () {
    expect(
      compareRunFileName(
        branch: 'Aluva',
        from: '2026-10-21',
        to: '2026-11-20',
      ),
      'Comparerun_Aluva_2026-10-21_to_2026-11-20.xlsx',
    );
    expect(
      compareRunFileName(
        branch: 'All branches',
        from: '2026-10-21',
        to: '2026-11-20',
      ),
      'Comparerun_All_branches_2026-10-21_to_2026-11-20.xlsx',
    );
  });

  test('a free name stays as it is, and the same folder gets the next number', () {
    final root = Directory.systemTemp.createTempSync('compare_export_');
    addTearDown(() => root.deleteSync(recursive: true));
    final documents = Directory(p.join(root.path, 'Documents'))..createSync();
    final downloads = Directory(p.join(root.path, 'Downloads'))..createSync();
    final plain = p.join(
      documents.path,
      'Comparerun_Aluva_2026-10-21_to_2026-11-20.xlsx',
    );

    expect(availableExportPath(plain), plain);

    File(plain).writeAsStringSync('first');
    expect(
      availableExportPath(plain),
      p.join(
        documents.path,
        'Comparerun_Aluva_2026-10-21_to_2026-11-20 (1).xlsx',
      ),
    );

    File(
      p.join(
        documents.path,
        'Comparerun_Aluva_2026-10-21_to_2026-11-20 (1).xlsx',
      ),
    ).writeAsStringSync('second');
    expect(
      availableExportPath(plain),
      p.join(
        documents.path,
        'Comparerun_Aluva_2026-10-21_to_2026-11-20 (2).xlsx',
      ),
    );

    final otherFolder = p.join(
      downloads.path,
      'Comparerun_Aluva_2026-10-21_to_2026-11-20.xlsx',
    );
    expect(availableExportPath(otherFolder), otherFolder);
  });
}
