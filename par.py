import json
import time
import requests
import hashlib
import uuid
import os
from bs4 import BeautifulSoup
from urllib.parse import urlparse, urljoin
import pandas as pd
from dateutil import parser as date_parser
import datetime

# ========================
# КОНСТАНТЫ
# ========================
MIN_NEWS_DATE = datetime.datetime(2025, 5, 27)  # Минимальная дата публикации
KEYWORDS = [  # Ключевые слова для фильтрации новостей
    "Тюмень", "Спорт", "Мероприятие", "Фестиваль", "Тюменская область",
    "Соревнования", "Открытие", "Скандал", "Финансы", "Наука", "Образование"
]

# ========================
# ОСНОВНАЯ ФУНКЦИЯ ПАРСЕРА
# ========================
def crawl_news_sites(start_urls, max_depth=2, max_sites=100):
    processed_sites = set()
    discovered_news_sites = set(start_urls)
    all_news_data = []
    site_reports = {}
    reports_dir = f"news_reports_{int(time.time())}"
    os.makedirs(reports_dir, exist_ok=True)
    print(f"Начало сбора данных. Отчеты будут сохранены в директории: {reports_dir}")

    depth = 0
    total_sites = len(start_urls)
    processed_count = 0

    while discovered_news_sites and depth < max_depth and len(processed_sites) < max_sites:
        url = discovered_news_sites.pop().strip()  # ← Удаление лишних пробелов
        if not url or url in processed_sites:
            continue
        domain = urlparse(url).netloc
        print(f"[{processed_count}/{total_sites}] Обрабатываю сайт: {url}")
        processed_count += 1

        try:
            headers = {
                'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0 Safari/537.36'
            }
            response = requests.get(url, headers=headers, timeout=60)  # ← Увеличен таймаут до 60 секунд
            if response.status_code != 200:
                print(f"Ошибка при загрузке {url}: код {response.status_code}")
                continue
            soup = BeautifulSoup(response.text, 'html.parser')
            news_data = extract_news_data(soup, url)

            if news_data:
                all_news_data.extend(news_data)
                if domain not in site_reports:
                    site_reports[domain] = []
                site_reports[domain].extend(news_data)
                print(f"Найдено {len(news_data)} новостей на {url}")

            links = soup.find_all('a', href=True)
            for link in links:
                new_site = urljoin(url, link['href']).strip()  # ← Удаление лишних пробелов
                if is_valid_news_url(new_site) and new_site not in processed_sites:
                    discovered_news_sites.add(new_site)
                    if urlparse(new_site).netloc not in [urlparse(u).netloc for u in processed_sites]:
                        total_sites += 1

            processed_sites.add(url)

        except Exception as e:
            print(f"Ошибка при обработке {url}: {str(e)}")
            processed_sites.add(url)
            processed_count += 1

        depth += 1

    if all_news_data:
        final_report_file = os.path.join(reports_dir, f"all_news_{int(time.time())}.json")
        with open(final_report_file, 'w', encoding='utf-8') as f:
            json.dump(all_news_data, f, ensure_ascii=False, indent=2)
        print(f"Создан итоговый отчет со всеми новостями: {final_report_file}")
        save_news_to_excel(all_news_data, reports_dir)
    else:
        print("Не удалось собрать данные о новостях.")

    return all_news_data, reports_dir


# ======================
# ИЗВЛЕЧЕНИЕ НОВОСТЕЙ
# ======================
def extract_news_data(soup, source_url):
    news_data = []
    site_id = generate_site_id(source_url)
    selectors = [
        {'container': 'article', 'title': ['h1', 'h2', 'h3'],
         'content': ['p.content', '.article-body p', '.article__text', '.article-content p'],
         'date': ['.pub-date', '.published', '.post-meta time', 'time']},
        {'container': 'div.news-item', 'title': ['h2', 'h3', '.title'],
         'content': ['p', '.summary', '.description', '.text'],
         'date': ['.news-date', '.meta .date']},
        {'container': 'div.article', 'title': ['.headline', '.title'],
         'content': ['.article-text', '.content'],
         'date': ['.article-date', '.pub-info']},
        {'container': '.news-card', 'title': ['.card-title'],
         'content': ['.card-text'],
         'date': ['.card-date']},
        {'container': '.story', 'title': ['.story-title'],
         'content': ['.story-content'],
         'date': ['.story-date']},
    ]

    for selector in selectors:
        news_elements = soup.select(selector['container'])
        if news_elements:
            for element in news_elements:
                title = ""
                for title_selector in selector['title']:
                    title_elem = element.select_one(title_selector)
                    if title_elem:
                        title = title_elem.get_text().strip()
                        break
                if not title:
                    continue

                content = ""
                for content_selector in selector['content']:
                    content_elems = element.select(content_selector)
                    if content_elems:
                        content = " ".join([p.get_text().strip() for p in content_elems])
                        break
                if not content:
                    paragraphs = element.find_all('p')
                    if paragraphs:
                        content = " ".join([p.get_text().strip() for p in paragraphs])

                full_text = (title + " " + content).lower()
                keyword_found = any(keyword.lower() in full_text for keyword in KEYWORDS)
                if not keyword_found:
                    continue

                pub_date_str = ""
                for date_selector in selector.get('date', []):
                    date_elem = element.select_one(date_selector)
                    if date_elem:
                        pub_date_str = date_elem.get_text().strip()
                        break

                pub_date = None
                if pub_date_str:
                    try:
                        pub_date = parse_date(pub_date_str)
                    except:
                        pass

                if pub_date and pub_date < MIN_NEWS_DATE:
                    continue

                news_url = ""
                link = element.find('a')
                if link and link.has_attr('href'):
                    news_url = urljoin(source_url, link['href'])

                content_preview = content[:200] + "..." if len(content) > 200 else content

                news_data.append({
                    "id": str(uuid.uuid4()),
                    "site_id": site_id,
                    "source_url": source_url,
                    "news_url": news_url,
                    "title": title,
                    "content": content_preview,
                    "full_content": content,
                    "timestamp": int(time.time()),
                    "collected_at": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime()),
                    "publication_date": pub_date.strftime("%Y-%m-%d %H:%M:%S") if pub_date else None,
                    "matched_keywords": [k for k in KEYWORDS if k.lower() in full_text]
                })
            if news_data:
                break

    if not news_data:
        headings = soup.find_all(['h1', 'h2', 'h3'])
        for heading in headings:
            title = heading.get_text().strip()
            if len(title) <= 10:
                continue
            content = ""
            next_elem = heading.next_sibling
            while next_elem and not (hasattr(next_elem, 'name') and next_elem.name in ['h1', 'h2', 'h3']):
                if hasattr(next_elem, 'get_text'):
                    content += next_elem.get_text().strip() + " "
                next_elem = next_elem.next_sibling

            full_text = (title + " " + content).lower()
            keyword_found = any(keyword.lower() in full_text for keyword in KEYWORDS)
            if not keyword_found:
                continue

            pub_date_str = heading.parent.get_text()[:100]
            pub_date = None
            try:
                pub_date = parse_date(pub_date_str)
            except:
                pass

            if pub_date and pub_date < MIN_NEWS_DATE:
                continue

            news_url = ""
            link = heading.find('a')
            if link and link.has_attr('href'):
                news_url = urljoin(source_url, link['href'])
            else:
                parent = heading.parent
                link = parent.find('a')
                if link and link.has_attr('href'):
                    news_url = urljoin(source_url, link['href'])

            content_preview = content[:200] + "..." if len(content) > 200 else content

            news_data.append({
                "id": str(uuid.uuid4()),
                "site_id": site_id,
                "source_url": source_url,
                "news_url": news_url,
                "title": title,
                "content": content_preview,
                "full_content": content,
                "timestamp": int(time.time()),
                "collected_at": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime()),
                "publication_date": pub_date.strftime("%Y-%m-%d %H:%M:%S") if pub_date else None,
                "matched_keywords": [k for k in KEYWORDS if k.lower() in full_text]
            })

    return news_data


# ====================
# ВСПОМОГАТЕЛЬНЫЕ ФУНКЦИИ
# ====================
def generate_site_id(url):
    parsed_url = urlparse(url)
    domain = parsed_url.netloc
    return hashlib.md5(domain.encode()).hexdigest()[:10]


def parse_date(date_str):
    return date_parser.parse(date_str, fuzzy=True)


def save_news_to_excel(news_data, directory=None):
    if not news_data:
        print("Нет данных для сохранения в Excel.")
        return None
    df = pd.DataFrame(news_data)
    columns_order = ['title', 'news_url', 'content', 'source_url', 'publication_date', 'collected_at', 'matched_keywords']
    df = df[columns_order]
    if directory:
        output_file = os.path.join(directory, f"collected_news_{int(time.time())}.xlsx")
    else:
        output_file = f"collected_news_{int(time.time())}.xlsx"
    with pd.ExcelWriter(output_file, engine='openpyxl') as writer:
        df.to_excel(writer, index=False, sheet_name='News')
    print(f"Собранные новости сохранены в Excel: {output_file}")
    return output_file


def is_valid_news_url(url):
    try:
        parsed = urlparse(url.strip())
        if parsed.scheme not in ('http', 'https'):
            return False
        if parsed.path.endswith(('.jpg', '.jpeg', '.png', '.gif', '.pdf', '.zip', '.mp3', '.mp4')):
            return False
        excluded_domains = [
            'facebook.com', 'twitter.com', 'instagram.com', 'youtube.com',
            'tiktok.com', 'linkedin.com', 'pinterest.com', 'reddit.com',
            'login', 'signup', 'register', 'account'
        ]
        if any(excluded in parsed.netloc.lower() for excluded in excluded_domains):
            return False
        return True
    except:
        return False


def discover_new_sources(soup, base_url):
    """Поиск новых потенциальных источников"""
    new_sources = set()
    links = soup.find_all('a', href=True)
    for link in links:
        href = link['href'].strip()
        full_url = urljoin(base_url, href)
        parsed = urlparse(full_url)
        if parsed.scheme not in ('http', 'https'):
            continue
        if any(domain in parsed.netloc.lower() for domain in [
            'facebook.com', 'twitter.com', 'instagram.com', 'youtube.com',
            'tiktok.com', 'linkedin.com', 'pinterest.com', 'reddit.com',
            'login', 'signup', 'register', 'account'
        ]):
            continue
        clean_domain = '.'.join(parsed.netloc.split('.')[-2:])
        clean_url = f"{parsed.scheme}://{clean_domain}"
        new_sources.add(clean_url)
    print(f"Найдено {len(new_sources)} потенциальных новых источников на странице {base_url}")
    return list(new_sources)


# ====================
# ТОЧКА ВХОДА
# ====================
def main():
    primary_urls = [
        ""
    ]
    primary_urls = [url.strip() for url in primary_urls if url.strip()]

    alternative_urls = [
        ""
    ]
    alternative_urls = [url.strip() for url in alternative_urls if url.strip()]

    print("Запуск парсера новостей...")
    start_time = time.time()
    all_news_data = []
    reports_dir = ""

    print("\n=== Обработка основных источников ===")
    all_news_data, reports_dir = crawl_news_sites(primary_urls, max_depth=2, max_sites=10)

    if not all_news_data:
        print("\n!!! Не удалось собрать данные с основных источников !!!")
        print("\n=== Переключаемся на альтернативные источники ===")
        all_news_data, alt_reports_dir = crawl_news_sites(alternative_urls, max_depth=2, max_sites=10)
        reports_dir = alt_reports_dir

    end_time = time.time()
    elapsed_time = end_time - start_time

    print(f"\nСбор данных завершен за {elapsed_time:.2f} секунд ({elapsed_time / 60:.2f} минут)")
    if all_news_data:
        print(f"Собрано {len(all_news_data)} новостей")
        print(f"Все отчеты сохранены в директории: {reports_dir}")
    else:
        print("Не удалось собрать данные о новостях ни из основных, ни из альтернативных источников.")
        print("Пожалуйста, проверьте подключение к интернету или добавьте дополнительные источники.")


# ====================
# АВТОМАТИЧЕСКИЙ ПЕРЕЗАПУСК
# ====================
if __name__ == "__main__":
    import time
    while True:
        try:
            print("🔄 Запуск парсера...")
            main()
            print("⏳ Ожидание 3 минут перед следующим запуском...")
            time.sleep(180)  # 3 минуты между запусками
        except KeyboardInterrupt:
            print("\n🛑 Парсер остановлен вручную.")
            break
        test_url = ""

try:
    headers = {
        'User-Agent': 'Mozilla/5.0'
    }
    response = requests.get(test_url, headers=headers, timeout=60)
    if response.status_code == 200:
        soup = BeautifulSoup(response.text, 'html.parser')
        news = extract_news_data(soup, test_url)
        print(f"Найдено новостей на {test_url}: {len(news)}")
        for n in news:
            print(n['title'], "-", n['publication_date'])
    else:
        print(f"Ошибка при тестировании {test_url}: {response.status_code}")
except Exception as e:
    print(f"Ошибка сети: {e}")