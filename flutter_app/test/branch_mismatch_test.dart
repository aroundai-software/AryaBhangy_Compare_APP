import 'package:aryabhangy_compare/state/compare_controller.dart';
import 'package:flutter_test/flutter_test.dart';

void main() {
  const branches = [
    allBranches,
    'Aluva',
    'Angamaly',
    'Bigwing Aluva',
    'Bigwing Angamaly',
  ];
  const aluva = 'Arya Bhangy Motors, Aluva - (2025-2026)';
  const bigwing = 'Arya Bhangy Motors, Bigwing Aluva - (2025-2026)';

  test('a different branch stops before a compare starts', () {
    final mismatch = branchMismatch(
      selected: 'Angamaly',
      companyName: aluva,
      branches: branches,
    );
    expect(mismatch, isNotNull);
    expect(mismatch!.tally, 'Aluva');
    expect(mismatch.app, 'Angamaly');
    expect(mismatch.body, contains('Tally : Aluva'));
    expect(mismatch.body, contains('App : Angamaly'));
    expect(mismatch.body, contains('choose the correct company or branch'));
  });

  test('the same branch and All branches can start', () {
    expect(
      branchMismatch(
        selected: 'Aluva',
        companyName: aluva,
        branches: branches,
      ),
      isNull,
    );
    expect(
      branchMismatch(
        selected: allBranches,
        companyName: aluva,
        branches: branches,
      ),
      isNull,
    );
  });

  test('the longer branch name wins', () {
    final mismatch = branchMismatch(
      selected: 'Aluva',
      companyName: bigwing,
      branches: branches,
    );
    expect(mismatch, isNotNull);
    expect(mismatch!.tally, 'Bigwing Aluva');
    expect(mismatch.app, 'Aluva');
    expect(
      branchMismatch(
        selected: 'Bigwing Aluva',
        companyName: bigwing,
        branches: branches,
      ),
      isNull,
    );
  });

  test('Angamally in Tally is the Angamaly branch', () {
    const company = 'Arya Bhangy Motors,Angamally Branch - (2025-2026)';
    expect(
      branchMismatch(
        selected: 'Angamaly',
        companyName: company,
        branches: branches,
      ),
      isNull,
    );
    expect(
      branchMismatch(
        selected: 'Aluva',
        companyName: company,
        branches: branches,
      )!.tally,
      'Angamaly',
    );
    expect(companyBranch(company, branches), 'Angamaly');
  });

  test('Bigwing Angamally keeps the longer branch', () {
    const company = 'Arya Bhangy Motors, Bigwing Angamally - (2025-2026)';
    expect(companyBranch(company, branches), 'Bigwing Angamaly');
    expect(
      branchMismatch(
        selected: 'Angamaly',
        companyName: company,
        branches: branches,
      )!.tally,
      'Bigwing Angamaly',
    );
  });

  test('a company with no branch stops', () {
    final mismatch = branchMismatch(
      selected: 'Aluva',
      companyName: 'Some other company',
      branches: branches,
    );
    expect(mismatch, isNotNull);
    expect(mismatch!.tally, 'Some other company');
    expect(mismatch.app, 'Aluva');
  });
}
