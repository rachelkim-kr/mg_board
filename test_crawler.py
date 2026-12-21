import unittest
from crawler import classify,extract,SOURCES,body_text,mask
class Tests(unittest.TestCase):
 def test_find(self):
  source=SOURCES[0]
  html='<table><tr><td>1</td><td><a href="view.do?bIdx=123">테스트 게시물</a></td><td>2026-12-21</td></tr></table>'
  row=extract(source,html)[0]
  self.assertEqual(row['title'],'테스트 게시물')
  self.assertIn('bIdx=123',row['url'])
  self.assertEqual(row['date'],'2026-12-21')
 def test_onclick(self):
  self.assertEqual(len(extract(SOURCES[0],'<table><tr><td><a href="#" onclick="fn_view(123)">테스트 글</a></td><td>2026.12.21</td></tr></table>')),1)
 def test_empty(self):
  self.assertEqual(extract(SOURCES[0],'<p>등록된 게시물이 없습니다.</p>'),[])
  with self.assertRaises(ValueError): extract(SOURCES[0],'<p>로그인</p>')
 def test_classify(self):
  self.assertEqual(classify('시청 운영에 대한 의견')['risk'],'미탐지')
  self.assertEqual(classify('최저가 판매합니다',promotion=True)['risk'],'검토')
  self.assertEqual(classify('최저가',promotion=True)['risk'],'참고')
  self.assertEqual(classify('일반 글','불법토토')['risk'],'높음')
 def test_body(self):
  self.assertEqual(body_text('<nav>광고</nav><div class="view_con">본문</div>'),'본문')
  self.assertEqual(body_text('<nav>광고</nav>'),'')
 def test_mask(self):
  self.assertNotIn('010-1234-5678',mask('연락처 010-1234-5678'))
if __name__=='__main__': unittest.main()
