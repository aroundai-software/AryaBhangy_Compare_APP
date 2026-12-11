import 'dart:io';

import 'package:file_picker/file_picker.dart';
import 'package:path/path.dart' as p;

/// Suggested Excel name for one compare: branch and date range.
String compareRunFileName({
  required String branch,
  required String from,
  required String to,
}) {
  final safeBranch = _fileToken(branch, empty: 'Branch');
  final start = _fileToken(from, empty: '');
  final end = _fileToken(to, empty: '');
  final range = start.isEmpty && end.isEmpty
      ? 'dates'
      : end.isEmpty
          ? start
          : start.isEmpty
              ? end
              : '${start}_to_$end';
  return 'Comparerun_${safeBranch}_$range.xlsx';
}

/// Keep [chosenPath] when that file is not already in the folder.
/// When it is, use the next free " (1)", " (2)", and so on.
String availableExportPath(String chosenPath) {
  if (!File(chosenPath).existsSync()) {
    return chosenPath;
  }
  final directory = p.dirname(chosenPath);
  final extension = p.extension(chosenPath);
  var stem = p.basenameWithoutExtension(chosenPath);
  stem = stem.replaceFirst(RegExp(r' \(\d+\)$'), '');
  for (var number = 1; number < 1000; number++) {
    final candidate = p.join(directory, '$stem ($number)$extension');
    if (!File(candidate).existsSync()) {
      return candidate;
    }
  }
  return p.join(
    directory,
    '$stem (${DateTime.now().microsecondsSinceEpoch})$extension',
  );
}

/// The folder the user picks. The file name stays the compare name.
/// A name already in that folder is saved as (1), (2), and so on.
Future<String?> pickCompareExportPath({
  required String dialogTitle,
  required String fileName,
}) async {
  final directory = await FilePicker.platform.getDirectoryPath(
    dialogTitle: dialogTitle,
  );
  if (directory == null || directory.isEmpty) {
    return null;
  }
  return availableExportPath(p.join(directory, fileName));
}

String _fileToken(String value, {required String empty}) {
  var text = value.trim();
  text = text.replaceAll(RegExp(r'[<>:"/\\|?*]'), '');
  text = text.replaceAll(RegExp(r'\s+'), '_');
  text = text.replaceAll(RegExp(r'_+'), '_');
  text = text.replaceAll(RegExp(r'^[_.]+|[_.]+$'), '');
  if (text.isEmpty) {
    return empty;
  }
  return text;
}
