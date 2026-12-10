import 'dart:ui' as ui;

import 'package:flutter/material.dart';
import 'package:path_drawing/path_drawing.dart';

/// Reconix icon drawn entirely in code (no images).
class ReconixIcon extends StatelessWidget {
  const ReconixIcon({super.key, this.size = 96, this.tile = true});

  final double size;
  final bool tile;

  @override
  Widget build(BuildContext context) => RepaintBoundary(
        child: SizedBox(
          width: size,
          height: size,
          child: CustomPaint(painter: _IconPainter(tile)),
        ),
      );
}

const _rD =
    r'M1098 581C1090 577 1080 572 1071 569C1062 566 1054 564 1045 562C1036 560 1027 557 1019 555C1011 553 1006 553 999 552C992 551 984 552 976 552C969 551 962 551 954 551C946 551 939 552 932 552C924 553 916 553 909 554C902 555 896 556 890 558C884 559 878 559 871 561C864 563 857 565 850 567C844 569 837 570 830 573C823 576 814 580 806 583C799 586 787 591 783 593C779 595 783 595 780 593C777 591 771 586 765 582C759 578 751 574 745 572C739 570 738 569 730 567C722 565 709 562 698 560C688 558 675 554 667 553C659 552 655 553 649 552C643 552 639 551 631 552C623 553 611 554 601 557C591 560 582 564 573 569C564 574 556 581 549 588C542 595 536 605 531 612C526 619 525 624 522 630C519 636 517 641 515 650C513 659 511 672 510 683L510 1380C510 1392 509 1405 510 1415C511 1425 512 1433 514 1440C516 1447 517 1452 520 1458C523 1464 527 1472 530 1477C533 1482 536 1486 540 1491C544 1496 551 1502 556 1507C561 1512 566 1515 572 1518C578 1521 583 1524 589 1526C595 1528 599 1530 608 1532C617 1534 633 1536 643 1537C653 1538 660 1537 669 1536C678 1535 690 1533 700 1531C710 1529 721 1528 731 1526C741 1524 750 1521 758 1517C766 1513 774 1509 781 1504C788 1499 795 1492 801 1486C807 1480 810 1475 815 1466C820 1457 825 1444 828 1433C831 1422 832 1411 833 1400L832 1040C832 1037 832 1023 832 1014C832 1005 833 1002 834 996C834 990 834 986 835 978C836 970 839 957 842 948C845 939 849 929 852 922C855 915 858 911 861 906C864 900 867 894 870 889C873 884 875 882 880 876C885 870 893 862 900 856C907 850 914 846 921 841C928 836 936 832 945 828C954 824 967 820 976 818C985 816 992 815 1000 814C1008 813 1016 813 1024 812C1032 811 1038 812 1048 810C1058 808 1072 805 1081 802C1090 799 1094 796 1100 793C1106 790 1110 786 1116 782C1122 778 1129 771 1133 766C1137 761 1139 759 1142 754C1145 749 1149 742 1152 735C1155 728 1158 720 1159 712C1160 704 1161 694 1161 685C1161 676 1160 666 1157 656C1154 646 1149 635 1145 628C1141 621 1140 618 1135 613C1130 608 1124 600 1118 595C1112 590 1106 585 1098 581Z';

const _sD =
    r'M1335 555C1327 557 1326 557 1319 560C1312 563 1302 567 1295 571C1288 575 1285 578 1280 582C1275 585 1270 587 1265 592C1260 597 1254 602 1248 609C1242 616 1234 627 1229 635C1224 643 1221 650 1218 657C1215 664 1213 670 1211 676C1209 682 1209 689 1208 694C1207 699 1205 699 1204 706C1203 713 1203 728 1204 737C1205 746 1210 752 1211 757C1212 762 1210 763 1211 766C1212 769 1212 771 1214 775C1216 779 1219 786 1222 792C1224 797 1226 803 1229 808C1232 813 1236 818 1240 822C1244 827 1245 831 1251 837C1257 843 1269 854 1277 860C1285 866 1291 869 1298 873C1305 877 1308 879 1317 882C1326 885 1341 890 1350 892C1359 894 1362 894 1368 894C1375 895 1381 897 1387 897C1393 897 1399 897 1405 896C1411 896 1414 897 1423 896C1432 895 1448 891 1457 889C1466 887 1470 884 1476 882C1483 879 1488 878 1496 874C1504 870 1517 861 1524 856C1531 851 1533 847 1538 843C1542 839 1547 835 1551 830C1555 825 1560 819 1564 811C1568 803 1575 788 1578 780C1581 772 1581 768 1582 762C1583 756 1585 752 1586 744C1587 736 1587 722 1586 713C1585 704 1584 697 1582 690C1580 683 1580 680 1577 673C1574 666 1570 657 1566 649C1562 641 1557 633 1550 625C1543 617 1534 608 1526 600C1518 592 1509 586 1499 580C1489 574 1475 568 1467 564C1459 560 1455 560 1450 558C1444 557 1438 554 1432 553C1426 552 1419 551 1413 550C1407 550 1402 548 1394 548C1386 548 1378 548 1368 549C1358 550 1343 553 1335 555Z';

const _stemHighlight =
    'M548 650 L548 1300';
const _shoulderHighlight =
    'M575 600 C625 575 690 580 735 628';
const _armHighlight =
    'M790 648 C880 600 990 575 1070 592';
const _innerReflect =
    'M845 900 C856 950 850 1005 832 1060';
const _sphereSheen =
    'M1335 580 C1385 566 1455 568 1494 604 L1498 645 C1445 622 1385 620 1332 628 Z';
const _sphereCatch =
    'M1262 700 C1262 668 1280 640 1306 628 C1312 660 1306 700 1288 726 C1276 724 1266 714 1262 700 Z';
const _sphereGlint =
    'M1508 738 C1546 760 1556 800 1530 826 C1514 806 1506 776 1508 738 Z';
const _sphereBottom =
    'M1360 872 C1400 886 1450 884 1480 866';

Color _c(int r, int g, int b, [double o = 1]) => Color.fromRGBO(r, g, b, o);

Paint _stroke(double w, Color c, {double blur = 0}) => Paint()
  ..style = PaintingStyle.stroke
  ..strokeWidth = w
  ..strokeCap = StrokeCap.round
  ..color = c
  ..maskFilter = blur > 0 ? MaskFilter.blur(BlurStyle.normal, blur) : null;

Paint _fill(Color c, {double blur = 0}) => Paint()
  ..color = c
  ..maskFilter = blur > 0 ? MaskFilter.blur(BlurStyle.normal, blur) : null;

class _IconPainter extends CustomPainter {
  _IconPainter(this.tile);

  final bool tile;

  static final Path _r = parseSvgPathData(_rD);
  static final Path _s = parseSvgPathData(_sD);
  static const _rOff = Offset(-78, -40);
  static const _sOff = Offset(-34, -16);
  static final Path _rShifted = _r.shift(_rOff);
  static final Path _sShifted = _s.shift(_sOff);
  static final Path _rFace =
      Path.combine(PathOperation.intersect, _r, _rShifted);
  static final Path _sFace =
      Path.combine(PathOperation.intersect, _s, _sShifted);
  static final Path _stem = parseSvgPathData(_stemHighlight);
  static final Path _shoulder = parseSvgPathData(_shoulderHighlight);
  static final Path _arm = parseSvgPathData(_armHighlight);
  static final Path _inner = parseSvgPathData(_innerReflect);
  static final Path _sheen = parseSvgPathData(_sphereSheen);
  static final Path _catch = parseSvgPathData(_sphereCatch);
  static final Path _glint = parseSvgPathData(_sphereGlint);
  static final Path _bottom = parseSvgPathData(_sphereBottom);

  @override
  void paint(Canvas canvas, Size size) {
    canvas.scale(size.width / 1000);

    if (tile) {
      final t = RRect.fromRectAndRadius(
        const Rect.fromLTWH(0, 0, 1000, 1000),
        const Radius.circular(225),
      );
      canvas.drawRRect(t, _fill(Colors.white));
      canvas.drawRRect(t.deflate(1.5), _stroke(3, _c(0, 0, 0, .08)));
    }
    canvas.translate(-255, -251);
    canvas.scale(.72);

    _drawR(canvas);
    _drawSphere(canvas);
  }

  void _drawR(Canvas canvas) {
    final r = _r;
    final shifted = _rShifted;
    final face = _rFace;

    canvas.drawPath(
      r,
      Paint()
        ..shader = ui.Gradient.linear(
          const Offset(0, 550),
          const Offset(0, 1540),
          [
            _c(18, 80, 58),
            _c(12, 80, 48),
            _c(36, 90, 66),
            _c(47, 79, 68),
            _c(52, 72, 63),
            _c(58, 81, 72),
          ],
          [0, .2, .45, .6, .8, 1],
        ),
    );

    canvas.save();
    canvas.clipPath(r);
    canvas.drawPath(r, _stroke(22, _c(111, 143, 132, .5), blur: 3.5));
    canvas.drawPath(r, _stroke(70, _c(29, 58, 48, .55), blur: 8));

    canvas.save();
    canvas.clipPath(face);
    canvas.drawPath(
      r,
      Paint()
        ..shader = ui.Gradient.linear(
          const Offset(0, 550),
          const Offset(0, 1540),
          [
            _c(12, 84, 45),
            _c(9, 74, 42),
            _c(2, 71, 34),
            _c(2, 68, 32),
            _c(0, 57, 27),
            _c(0, 47, 23),
            _c(0, 45, 21),
            _c(0, 57, 26),
            _c(0, 64, 29),
            _c(1, 74, 34),
            _c(0, 60, 28),
            _c(0, 55, 26),
          ],
          [0, .07, .354, .475, .515, .556, .596, .758, .838, .879, .96, 1],
        ),
    );
    canvas.drawPath(r, _stroke(160, _c(0, 22, 9, .85), blur: 3.5));
    canvas.drawPath(r, _stroke(100, _c(14, 64, 40, .95), blur: 3.5));
    canvas.drawPath(r, _stroke(40, _c(0, 12, 2, .95)));
    canvas.drawPath(r, _stroke(14, _c(70, 110, 95, .85), blur: 1.5));
    canvas.drawPath(shifted, _stroke(64, _c(22, 110, 70, .6), blur: 3.5));
    canvas.drawPath(shifted, _stroke(24, _c(0, 16, 4, .9), blur: 1.5));
    canvas.restore();

    canvas.drawPath(shifted, _stroke(3, _c(2, 21, 11, .25), blur: 1.5));

    canvas.drawPath(_stem, _stroke(9, _c(168, 208, 188, .3), blur: 3.5));
    canvas.drawPath(_shoulder, _stroke(14, _c(207, 232, 218, .85), blur: 1.5));
    canvas.drawPath(_arm, _stroke(12, _c(169, 212, 189, .6), blur: 1.5));
    canvas.drawPath(_inner, _stroke(10, _c(47, 194, 124, .6), blur: 3.5));
    canvas.drawOval(
      Rect.fromCenter(center: const Offset(1088, 705), width: 24, height: 92),
      _fill(_c(255, 255, 255, .45), blur: 1.5),
    );
    canvas.drawPath(r, _stroke(5, _c(127, 154, 144, .7), blur: 1.5));
    canvas.restore();
  }

  void _drawSphere(Canvas canvas) {
    final s = _s;
    final shifted = _sShifted;
    final face = _sFace;

    canvas.drawPath(
      s,
      Paint()
        ..shader = ui.Gradient.linear(
          const Offset(1330, 560),
          const Offset(1586, 860),
          [_c(10, 60, 35), _c(43, 70, 58), _c(94, 112, 106)],
          [0, .5, 1],
        ),
    );

    canvas.save();
    canvas.clipPath(s);
    canvas.drawPath(s, _stroke(16, _c(156, 176, 168, .7), blur: 3.5));

    canvas.save();
    canvas.clipPath(face);
    canvas.drawPath(
      s,
      Paint()
        ..shader = ui.Gradient.linear(
          const Offset(0, 560),
          const Offset(0, 880),
          [
            _c(7, 75, 43),
            _c(10, 70, 40),
            _c(0, 66, 30),
            _c(17, 86, 49),
            _c(32, 107, 66),
          ],
          [0, .3, .65, .85, 1],
        ),
    );
    canvas.drawPath(s, _stroke(120, _c(0, 24, 10, .7), blur: 3.5));
    canvas.drawPath(s, _stroke(70, _c(14, 70, 44, .85), blur: 3.5));
    canvas.drawPath(s, _stroke(22, _c(0, 14, 5, .8)));
    canvas.drawPath(s, _stroke(12, _c(95, 140, 120, .7), blur: 1.5));
    canvas.drawPath(shifted, _stroke(40, _c(30, 130, 84, .5), blur: 8));
    canvas.drawPath(shifted, _stroke(14, _c(0, 16, 6, .45), blur: 3.5));
    canvas.restore();

    canvas.drawPath(
      _sheen,
      Paint()
        ..shader = ui.Gradient.linear(
          const Offset(0, 568),
          const Offset(0, 645),
          [const Color(0xF2CFE8DA), const Color(0x8C6FAE92)],
        )
        ..maskFilter = const MaskFilter.blur(BlurStyle.normal, 1.5),
    );
    canvas.drawPath(_catch, _fill(_c(213, 236, 223, .55), blur: 3.5));
    canvas.drawRRect(
      RRect.fromRectAndRadius(
        const Rect.fromLTWH(1466, 676, 38, 58),
        const Radius.circular(6),
      ),
      _fill(_c(180, 216, 197, .6), blur: 1.5),
    );
    canvas.drawRRect(
      RRect.fromRectAndRadius(
        const Rect.fromLTWH(1376, 672, 64, 48),
        const Radius.circular(4),
      ),
      _fill(_c(42, 154, 104, .3), blur: 3.5),
    );
    canvas.drawPath(_glint, _fill(_c(34, 184, 120, .9), blur: 1.5));
    canvas.drawPath(_bottom, _stroke(12, _c(76, 200, 144, .65), blur: 3.5));
    canvas.drawPath(s, _stroke(6, _c(169, 189, 181, .6), blur: 1.5));
    canvas.restore();
  }

  @override
  bool shouldRepaint(covariant _IconPainter old) => old.tile != tile;
}
