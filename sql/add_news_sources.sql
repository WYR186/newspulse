-- 批量添加优质新闻源
-- 执行: cat sql/add_news_sources.sql | docker compose exec -T db psql -U admin -d newspulse

-- 第一类：国际综合新闻
INSERT INTO sources (name, url, kind, enabled, weight) VALUES
('Reuters Top News', 'https://feeds.reuters.com/reuters/topNews', 'rss', true, 1.5),
('AP News', 'https://apnews.com/hub/ap-top-news/feed', 'rss', true, 1.5),
('BBC News', 'http://feeds.bbc.co.uk/news/rss.xml', 'rss', true, 1.5),
('The Guardian World', 'https://www.theguardian.com/world/rss', 'rss', true, 1.3),
('Al Jazeera', 'https://www.aljazeera.com/xml/rss/all.xml', 'rss', true, 1.2),

-- 第二类：科技专业
('TechCrunch', 'http://feeds.techcrunch.com/TechCrunch/', 'rss', true, 1.4),
('The Verge', 'https://www.theverge.com/rss/index.xml', 'rss', true, 1.3),
('Hacker News', 'https://news.ycombinator.com/rss', 'rss', true, 1.2),
('ArXiv Computer Science', 'http://arxiv.org/rss/cs', 'rss', false, 0.8),
('Medium Technology', 'https://medium.com/feed/tag/technology', 'rss', true, 1.0),

-- 第三类：金融与宏观
('Financial Times', 'https://www.ft.com/?format=rss', 'rss', true, 1.4),
('Bloomberg Markets', 'https://www.bloomberg.com/feed/podcast/etf-report.rss', 'rss', true, 1.3),
('CNBC', 'https://www.cnbc.com/id/100003114/device/rss/rss.html', 'rss', true, 1.3),
('Seeking Alpha', 'https://seekingalpha.com/feed.xml', 'rss', true, 1.0),

-- Google News 聚合源
('Google News', 'https://news.google.com/rss', 'rss', true, 1.2),
('Google News Technology', 'https://news.google.com/rss/search?q=technology', 'rss', true, 1.1),
('Google News Business', 'https://news.google.com/rss/search?q=business', 'rss', true, 1.0)

ON CONFLICT (url) DO NOTHING;
