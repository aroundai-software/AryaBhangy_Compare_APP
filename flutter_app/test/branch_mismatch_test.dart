import 'package:aryabhangy_compare/state/compare_controller.dart';
import 'package:flutter_test/flutter_test.dart';

void main() {
  const aluvaCompany = 'Arya Bhangy Motors, Aluva - (2026-2027)';
  const paravoorCompany = 'Arya Bhangy Motors, Paravoor Branch - (2026-27)';
  const bigwingCompany = 'HONDA BIGWING (2026-27)';
  const links = {
    aluvaCompany: 'Aluva',
    paravoorCompany: 'Paravur',
    bigwingCompany: 'Bigwing Aluva',
    'Arya Bhangy Motors,Angamally Branch - (2026-2027)': 'Angamaly',
  };

  test('a different linked branch stops before a compare starts', () {
    final mismatch = branchMismatch(
      selected: 'Angamaly',
      companyName: aluvaCompany,
      companyBranchByCompany: links,
    );
    expect(mismatch, isNotNull);
    expect(mismatch!.unlinked, isFalse);
    expect(mismatch.tally, aluvaCompany);
    expect(mismatch.linkedBranch, 'Aluva');
    expect(mismatch.app, 'Angamaly');
    expect(mismatch.body, contains('Linked branch : Aluva'));
    expect(mismatch.body, contains('App : Angamaly'));
  });

  test('the same linked branch and All branches can start', () {
    expect(
      branchMismatch(
        selected: 'Aluva',
        companyName: aluvaCompany,
        companyBranchByCompany: links,
      ),
      isNull,
    );
    expect(
      branchMismatch(
        selected: allBranches,
        companyName: aluvaCompany,
        companyBranchByCompany: links,
      ),
      isNull,
    );
  });

  test('Paravoor company links to Paravur', () {
    expect(
      linkedBranchForCompany(paravoorCompany, links),
      'Paravur',
    );
    expect(
      branchMismatch(
        selected: 'Paravur',
        companyName: paravoorCompany,
        companyBranchByCompany: links,
      ),
      isNull,
    );
    expect(
      branchMismatch(
        selected: 'Aluva',
        companyName: paravoorCompany,
        companyBranchByCompany: links,
      )!.linkedBranch,
      'Paravur',
    );
  });

  test('Bigwing company does not match Aluva by name', () {
    final mismatch = branchMismatch(
      selected: 'Aluva',
      companyName: bigwingCompany,
      companyBranchByCompany: links,
    );
    expect(mismatch, isNotNull);
    expect(mismatch!.linkedBranch, 'Bigwing Aluva');
    expect(mismatch.app, 'Aluva');
    expect(
      branchMismatch(
        selected: 'Bigwing Aluva',
        companyName: bigwingCompany,
        companyBranchByCompany: links,
      ),
      isNull,
    );
  });

  test('an unlinked company stops', () {
    final mismatch = branchMismatch(
      selected: 'Aluva',
      companyName: 'Some other company',
      companyBranchByCompany: links,
    );
    expect(mismatch, isNotNull);
    expect(mismatch!.unlinked, isTrue);
    expect(mismatch.dialogTitle, BranchCompanyMismatch.unlinkedTitle);
    expect(mismatch.tally, 'Some other company');
    expect(mismatch.body, contains('Link this company'));
  });

  test('All branches with an unlinked company stops', () {
    final mismatch = branchMismatch(
      selected: allBranches,
      companyName: 'DEEPA PAUL',
      companyBranchByCompany: links,
    );
    expect(mismatch, isNotNull);
    expect(mismatch!.unlinked, isTrue);
  });

  test('companiesLinkedToBranch lists other companies on the same branch', () {
    final shared = {
      'Company A (2025-26)': 'Aluva',
      'Company A (2026-27)': 'Aluva',
      paravoorCompany: 'Paravur',
    };
    expect(
      companiesLinkedToBranch('Aluva', shared, excludingCompany: 'Company A (2026-27)'),
      ['Company A (2025-26)'],
    );
    expect(
      companiesLinkedToBranch('Aluva', shared),
      ['Company A (2025-26)', 'Company A (2026-27)'],
    );
    expect(
      companiesLinkedToBranch('Paravur', shared, excludingCompany: paravoorCompany),
      isEmpty,
    );
  });

  test('sortedCompanyBranchLinks orders by branch then company', () {
    final sorted = sortedCompanyBranchLinks({
      'Z Company': 'Paravur',
      'A Company': 'Aluva',
      'B Company': 'Aluva',
    });
    expect(
      sorted.map((e) => '${e.key}->${e.value}').toList(),
      [
        'A Company->Aluva',
        'B Company->Aluva',
        'Z Company->Paravur',
      ],
    );
  });
}
