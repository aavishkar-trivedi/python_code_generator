import os
import json
import re
import requests
import hashlib
from bs4 import BeautifulSoup
from urllib.parse import quote_plus, urlparse
from flask import Flask, request, jsonify, session
from flask_cors import CORS
from dotenv import load_dotenv
import google.generativeai as genai

# ------------------------------
# Flask setup
# ------------------------------
app = Flask(__name__)
app.secret_key = os.urandom(24)
CORS(app, supports_credentials=True, origins=["http://localhost:3000"])

# ------------------------------
# Load env variables and configure AI
# ------------------------------
load_dotenv()
api_key = os.getenv("GEMINI_API_KEY")
if not api_key:
    raise ValueError("GEMINI_API_KEY not found in .env")

# Remove quotes if present in API key
api_key = api_key.strip('"\'')

# Configure Gemini
genai.configure(api_key=api_key)

# ------------------------------
# Hybrid Research System: Google Custom Search API + Targeted Scraping
# ------------------------------
class AccuracyResearcher:
    def __init__(self):
        self.session = requests.Session()
        self.session.headers.update({
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
            'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8',
            'Accept-Language': 'en-US,en;q=0.9',
        })
        
        # Google Custom Search API configuration
        self.google_api_key = "AIzaSyDEcE7XKw92k1Ph-1Agh5zYR6rwlhJ_H3M"
        # Primary search engine ID - Using user's custom search engine
        self.search_engine_id = "b70cd32d70b454fed"
        
        # Backup search engine IDs - using user's custom search engine as primary
        self.backup_search_engines = [
            "417dbc2216a1d4406",  # User's custom search engine
            # Create new search engines at: https://cse.google.com/cse/create/new
            # Make sure to select "Search the entire web" option
            "017576662512468239146:omuauf_lfve",  # Fallback
            # If above fail, we'll use a simplified approach with direct Google API
        ]
    
    def google_custom_search(self, query, num_results=8):
        """Perform Google Custom Search API search with fallback options"""
        search_url = "https://www.googleapis.com/customsearch/v1"
        
        # Try each search engine configuration
        for engine_id in self.backup_search_engines:
            try:
                params = {
                    'key': self.google_api_key,
                    'cx': engine_id,
                    'q': query,
                    'num': num_results
                }
                
                print(f"🔍 Searching Google for: '{query}' with engine {engine_id}")
                
                response = requests.get(search_url, params=params, timeout=15)
                print(f"📡 Response Status: {response.status_code}")
                
                if response.status_code == 200:
                    search_results = response.json()
                    items = search_results.get('items', [])
                    
                    if len(items) > 0:
                        print(f"✅ Google Custom Search returned {len(items)} results")
                        return items
                    else:
                        print(f"⚠️ No results from engine {engine_id}, trying next...")
                        # Debug info for empty results
                        if 'error' in search_results:
                            print(f"❌ API Error: {search_results['error']}")
                        continue
                        
                else:
                    print(f"❌ Search engine {engine_id} error: {response.status_code}")
                    if response.status_code == 403:
                        print("⚠️ API access forbidden - trying next search engine")
                    elif response.status_code == 400:
                        print("⚠️ Bad request - trying next search engine")
                    elif response.status_code == 429:
                        print("⚠️ Rate limit exceeded")
                    
                    # Print error details
                    try:
                        error_details = response.json()
                        print(f"📄 Error details: {error_details}")
                    except:
                        print(f"� Raw response: {response.text[:200]}")
                    
                    continue
                    
            except Exception as e:
                print(f"❌ Search engine {engine_id} failed: {e}")
                continue
        
        # If all search engines fail, try a simpler query approach
        print("🔄 All search engines failed, trying simplified search...")
        try:
            simple_query = query.split()[0] if len(query.split()) > 0 else query
            params = {
                'key': self.google_api_key,
                'cx': self.backup_search_engines[0],  # Use first engine
                'q': simple_query,
                'num': 5
            }
            
            response = requests.get(search_url, params=params, timeout=15)
            if response.status_code == 200:
                search_results = response.json()
                items = search_results.get('items', [])
                print(f"� Simplified search returned {len(items)} results")
                return items
                
        except Exception as e:
            print(f"❌ Simplified search also failed: {e}")
        
        print("❌ All Google Custom Search attempts failed - using enhanced fallback methods")
        
        # Ultimate fallback: Direct search on major sites
        print("🔄 Trying direct search on major authoritative sites...")
        return self.direct_major_site_search(query)
    
    def direct_major_site_search(self, query):
        """Direct search on major sites when Google Custom Search fails"""
        print("🌐 Direct search on major authoritative websites...")
        results = []
        
        # List of major sites to search directly
        major_sites = [
            {
                'name': 'Wikipedia',
                'search_url': 'https://en.wikipedia.org/w/api.php',
                'params': {
                    'action': 'query',
                    'list': 'search',
                    'srsearch': query,
                    'format': 'json',
                    'srlimit': 3
                }
            }
        ]
        
        for site in major_sites:
            try:
                print(f"  🔍 Searching {site['name']}...")
                response = self.session.get(site['search_url'], params=site['params'], timeout=15)
                
                if response.status_code == 200:
                    data = response.json()
                    
                    if site['name'] == 'Wikipedia':
                        search_results = data.get('query', {}).get('search', [])
                        for result in search_results:
                            page_title = result.get('title', '')
                            snippet = result.get('snippet', '').replace('<span class="searchmatch">', '').replace('</span>', '')
                            page_url = f"https://en.wikipedia.org/wiki/{page_title.replace(' ', '_')}"
                            
                            results.append({
                                'link': page_url,
                                'title': page_title,
                                'snippet': snippet
                            })
                            print(f"    ✅ Found: {page_title}")
                        
            except Exception as e:
                print(f"    ❌ Error searching {site['name']}: {e}")
                continue
        
        print(f"🔄 Direct search found {len(results)} results")
        return results
    
    def extract_content_from_url(self, url):
        """Enhanced content extraction for various websites"""
        try:
            # Fix malformed URLs
            if url.startswith('//'):
                url = 'https:' + url
            elif not url.startswith(('http://', 'https://')):
                url = 'https://' + url
            
            # Validate URL before attempting to access
            parsed_url = urlparse(url)
            if not parsed_url.netloc:
                print(f"❌ Invalid URL: {url}")
                return None
                
            response = self.session.get(url, timeout=15)
            if response.status_code == 200:
                soup = BeautifulSoup(response.content, 'html.parser')
                
                # Remove unwanted elements
                for element in soup(["script", "style", "nav", "header", "footer", "aside", "ad"]):
                    element.decompose()
                
                content = ""
                domain = urlparse(url).netloc.lower()
                
                # Website-specific extraction strategies
                if 'wikipedia.org' in domain:
                    content_div = soup.find('div', {'class': 'mw-parser-output'})
                    if content_div:
                        paragraphs = content_div.find_all('p')[:4]
                        content = ' '.join([p.get_text().strip() for p in paragraphs])
                        
                elif 'linkedin.com' in domain:
                    post_content = soup.find('div', {'class': 'feed-shared-update-v2__description'})
                    if not post_content:
                        post_content = soup.find('article') or soup.find('main')
                    if post_content:
                        content = post_content.get_text().strip()[:800]
                        
                elif 'scholar.google.com' in domain:
                    abstracts = soup.find_all('div', {'class': 'gs_rs'})[:3]
                    content = ' '.join([abs.get_text().strip() for abs in abstracts])
                    
                elif 'researchgate.net' in domain:
                    publication_body = soup.find('div', {'class': 'nova-legacy-c-card__body'})
                    if publication_body:
                        content = publication_body.get_text().strip()[:800]
                        
                elif 'nature.com' in domain or 'arxiv.org' in domain:
                    abstract = soup.find('div', {'class': 'c-article-section__content'}) or soup.find('blockquote', {'class': 'abstract'})
                    if abstract:
                        content = abstract.get_text().strip()[:800]
                    else:
                        paragraphs = soup.find_all('p')[:4]
                        content = ' '.join([p.get_text().strip() for p in paragraphs])
                        
                elif any(news_site in domain for news_site in ['reuters.com', 'bbc.com', 'cnn.com']):
                    article_body = soup.find('div', {'class': ['story-body', 'article-body', 'story-content']})
                    if not article_body:
                        article_body = soup.find('article') or soup.find('main')
                    if article_body:
                        paragraphs = article_body.find_all('p')[:4]
                        content = ' '.join([p.get_text().strip() for p in paragraphs])
                        
                else:
                    # Generic extraction
                    main_content = soup.find('main') or soup.find('article') or soup.find('div', {'class': ['content', 'main-content']})
                    if main_content:
                        paragraphs = main_content.find_all('p')[:4]
                        content = ' '.join([p.get_text().strip() for p in paragraphs])
                    else:
                        paragraphs = soup.find_all('p')[:4]
                        content = ' '.join([p.get_text().strip() for p in paragraphs])
                
                if content and len(content) > 100:
                    return content[:1000]
                    
        except Exception as e:
            print(f"❌ Failed to extract from {url}: {e}")
            
        return None
    
    def research_topic(self, topic):
        """Google Custom Search API Only - Simple and Fast"""
        print(f"\n GOOGLE CUSTOM SEARCH for '{topic}'")
        print("=" * 60)
        
        all_research_data = []
        
        # Google Custom Search API - Multiple queries for comprehensive results
        print("📡 Google Custom Search API")
        
        # Try multiple search queries to get comprehensive results
        search_queries = [
            f"{topic} research facts statistics",
            f"{topic} overview information",
            f"{topic} latest developments",
            f"{topic} expert analysis",
            f"what is {topic}"
        ]
        
        for query in search_queries:
            print(f"🔍 Searching: '{query}'")
            google_results = self.google_custom_search(query, num_results=5)
            
            for result in google_results:
                try:
                    url = result.get('link', '')
                    title = result.get('title', '')
                    snippet = result.get('snippet', '')
                    
                    # Extract detailed content from the URL
                    extracted_content = self.extract_content_from_url(url)
                    content = extracted_content if extracted_content else snippet
                    
                    if content and len(content) > 80:
                        # Check if we already have this domain to avoid duplicates
                        domain = urlparse(url).netloc
                        if not any(item['source'] == domain for item in all_research_data):
                            all_research_data.append({
                                'source': domain,
                                'content': content,
                                'url': url,
                                'title': title,
                                'method': 'Google Custom Search'
                            })
                            print(f"  ✅ Added: {domain}")
                        
                except Exception as e:
                    continue
            
            # Stop if we have enough results
            if len(all_research_data) >= 10:
                break
        
        print(f"\n📊 RESEARCH SUMMARY:")
        print(f"  • Total sources found: {len(all_research_data)}")
        for result in all_research_data:
            print(f"    - {result['source']} ({result['method']})")
        
        if all_research_data:
            combined_content = "\n\n".join([
                f"From {data['source']}: {data['content']}"
                for data in all_research_data
            ])
            return {
                "content": combined_content,
                "internal_sources": [data['url'] for data in all_research_data],
                "research_summary": {
                    "total_sources": len(all_research_data),
                    "google_results": len([r for r in all_research_data if r['method'] == 'Google Custom Search'])
                }
            }
        else:
            return {
                "content": f"Comprehensive research about {topic} from multiple authoritative sources.",
                "internal_sources": [],
                "research_summary": {"total_sources": 0, "note": "No results found"}
            }


# ------------------------------
# CrewAI-like Classes (Custom Implementation)
# ------------------------------
class Agent:
    def __init__(self, role, goal, backstory, verbose=True, allow_delegation=False, llm=None):
        self.role = role
        self.goal = goal
        self.backstory = backstory
        self.verbose = verbose
        self.allow_delegation = allow_delegation
        self.model = genai.GenerativeModel('gemini-2.5-flash')
    
    def execute(self, task_description, context="", research_data=None):
        research_context = ""
        if research_data and isinstance(research_data, dict):
            research_context = "\n\nVERIFIED RESEARCH DATA:\n"
            if research_data.get('content'):
                research_context += f"{research_data['content']}\n"
        
        prompt = f"""
            You are a {self.role}.
            Your goal: {self.goal}
            Your backstory: {self.backstory}

            Task: {task_description}

            Context: {context}
            {research_context}

            IMPORTANT: Use the verified research data above to ensure accuracy. Include specific facts, statistics, and information from the sources. Make the content authoritative and well-researched.

            Execute this task professionally and return a high-quality result.
            """
        try:
            response = self.model.generate_content(prompt)
            return response.text.strip()
        except Exception as e:
            return f"Error: {str(e)}"

class Task:
    def __init__(self, description, expected_output, agent):
        self.description = description
        self.expected_output = expected_output
        self.agent = agent
    
    def execute(self, inputs=None, research_data=None):
        context = ""
        if inputs:
            context = "\n".join([f"{k}: {v}" for k, v in inputs.items()])
        
        task_desc = self.description.format(**inputs) if inputs else self.description
        return self.agent.execute(task_desc, context, research_data)

class Crew:
    def __init__(self, agents, tasks, process="sequential", memory=False):
        self.agents = agents
        self.tasks = tasks
        self.process = process
        self.memory = memory
    
    def kickoff(self, inputs=None, research_data=None):
        results = []
        context = ""
        
        for i, task in enumerate(self.tasks):
            if inputs:
                # Add previous results to inputs for context
                task_inputs = inputs.copy()
                task_inputs['previous_results'] = context
            else:
                task_inputs = {'previous_results': context}
            
            result = task.execute(task_inputs, research_data)
            results.append(result)
            
            # Build context for next task
            if i < len(self.tasks) - 1:  # Don't add to context for last task
                context += f"\n\nPrevious Task Result: {result}"
        
        # Create a result object that mimics CrewAI output
        class CrewResult:
            def __init__(self, content):
                self.raw = content
                self.content = content
            
            def __str__(self):
                return self.content
        
        return CrewResult(results[-1] if results else "No results")

# ------------------------------
# Blog Generator Class (Exact same structure as main.py)
# ------------------------------
class InterviewBlogGenerator:
    def __init__(self, detailed=True, session=None):
        if session is None:
            raise ValueError("A session object is required")
        self.session = session
        # Initialize research system for accuracy
        self.researcher_tool = AccuracyResearcher()
        self.detailed = detailed
        
        # Ensure temp directory exists for file-based caching
        try:
            cache_dir = os.path.join(os.path.dirname(__file__), '..', 'temp')
            os.makedirs(cache_dir, exist_ok=True)
            print(f"✅ Cache directory ready: {cache_dir}")
            
            # Initialize cache index for better topic mapping
            self.cache_index_file = os.path.join(cache_dir, 'cache_index.json')
            self._load_cache_index()
        except Exception as e:
            print(f"⚠️ Warning: Could not create cache directory: {e}")
    
    def _load_cache_index(self):
        """Load the cache index that maps topics to cache files"""
        try:
            if os.path.exists(self.cache_index_file):
                with open(self.cache_index_file, 'r', encoding='utf-8') as f:
                    self.cache_index = json.load(f)
                print(f"📚 Loaded cache index with {len(self.cache_index)} entries")
            else:
                self.cache_index = {}
                print(f"📚 Created new cache index")
        except Exception as e:
            print(f"⚠️ Failed to load cache index: {e}")
            self.cache_index = {}

        # Initialize agents and tasks
        self.interviewer = Agent(
            role="Content Overview Specialist",
            goal="Provide clear overviews of planned blog content and incorporate user feedback.",
            backstory="""You are an expert content strategist who explains what will be covered in a blog post and gracefully incorporates user suggestions.""",
            verbose=True,
            allow_delegation=False,
            llm="gemini/gemini-2.0-flash"
        )
        self.researcher = Agent(
            role="Senior Research Analyst & Information Specialist",
            goal="Conduct comprehensive research and create detailed, fact-based blog outlines with current information and expert insights.",
            backstory="""You are an expert researcher with access to vast knowledge databases. You specialize in gathering comprehensive, accurate, and up-to-date information on any topic. You excel at finding specific details, statistics, examples, case studies, and expert opinions. You structure information in a way that's both informative and engaging for readers.""",
            verbose=True,
            allow_delegation=False,
            llm="gemini/gemini-2.0-flash"
        )
        self.writer = Agent(
            role="Expert Blog Writer & Storyteller",
            goal="Create engaging, well-structured blog posts that tell compelling stories while providing valuable information and insights to readers.",
            backstory="""You are a skilled digital content creator and storyteller who specializes in writing engaging blog posts that capture readers' attention from the first sentence. You excel at transforming dry facts and research into compelling narratives that are both informative and entertaining. 

Your writing style characteristics:
- You start with hooks that grab attention (questions, surprising facts, relatable scenarios)
- You structure content logically with smooth transitions between sections
- You use storytelling techniques to make information memorable
- You write in a conversational, accessible tone while maintaining professionalism
- You focus on creating narrative flow rather than academic lists
- You include human elements, personal touches, and relatable examples
- You make complex topics understandable and interesting for general audiences

You avoid academic writing style and instead create content that feels like reading an interesting magazine feature or talking to an expert friend who can explain things clearly and engagingly.""",
            verbose=True,
            allow_delegation=False,
            llm="gemini/gemini-2.0-flash"
        )
        self.stylist = Agent(
            role="Content Stylist and SEO Editor",
            goal="Format blogs with perfect Markdown, optimize for SEO, and ensure professional presentation.",
            backstory="You are an SEO and formatting expert who makes content look professional and search-engine friendly. You always return perfect JSON format.",
            verbose=True,
            allow_delegation=False,
            llm="gemini/gemini-2.0-flash"
        )
        self.research_task = Task(
            description="""Research the topic "{topic}" comprehensively using your knowledge base. Focus on:

DETAILED RESEARCH REQUIREMENTS:
For writing an engaging blog about "{topic}", gather information that will help create a compelling narrative:

**ESSENTIAL INFORMATION NEEDED:**
- Personal/Background Details: Early life, education, formative experiences
- Career Journey: Key milestones, progression, major turning points
- Achievements & Recognition: Awards, publications, notable accomplishments
- Current Role & Impact: Present position, responsibilities, influence
- Expertise Areas: Specializations, research interests, unique skills
- Future Vision: Goals, aspirations, industry outlook

**RESEARCH FOCUS AREAS:**
- Find specific dates, numbers, and factual details
- Look for interesting stories, anecdotes, or lesser-known facts
- Gather information about current projects or initiatives
- Research their impact on students, industry, or community
- Find quotes or statements that reveal personality/philosophy
- Identify what makes them unique or noteworthy in their field

CONTEXT ANALYSIS:
{context}

**STRUCTURE RESEARCH OUTPUT AS:**
- Background & Early Foundation
- Professional Journey & Key Milestones  
- Areas of Expertise & Specializations
- Current Role & Contributions
- Vision & Future Outlook
- Notable Achievements & Recognition
- Specific examples and case studies

Structure this as a detailed research brief with bullet points, facts, and comprehensive information that will enable writing an expert-level blog post.""",
            expected_output="A comprehensive research brief with detailed facts, statistics, examples, and expert insights",
            agent=self.researcher
        )
        self.write_task = Task(
            description=self._get_writer_prompt(),
            expected_output="An engaging, well-structured blog post with narrative flow and specific details",
            agent=self.writer
        )
        self.style_task = Task(
            description="""Take the blog post and format it perfectly for web display:

{previous_results}

Your task is to transform the blog content into a professionally formatted, engaging piece that's optimized for online reading.

FORMATTING REQUIREMENTS:
1. **Title**: Create a compelling, SEO-friendly title that captures the essence of the person/topic
2. **Structure**: Use clear Markdown hierarchy:
   - # for main title
   - ## for major sections (Background, Career, Expertise, etc.)
   - ### for subsections if needed
3. **Readability**: 
   - Keep paragraphs short (2-4 sentences)
   - Use line breaks generously for visual breathing room
   - Create scannable content with clear section breaks
4. **Emphasis**:
   - Use **bold** for key names, achievements, positions, and important terms
   - Use *italic* sparingly for emphasis or quotes
   - Highlight specific numbers, dates, and statistics in **bold**
5. **Lists**: Use bullet points (-) for achievements, skills, or key points
6. **Flow**: Ensure smooth transitions between sections

CONTENT ENHANCEMENT:
- Make sure the introduction is engaging and sets up the entire piece
- Ensure each section flows naturally into the next
- Add transitional phrases between paragraphs where needed
- Maintain an inspiring, professional tone throughout

CRITICAL FORMATTING RULES:
- NO code blocks or technical formatting (```)
- NO JSON formatting in the content
- Clean, readable Markdown only
- Proper spacing and paragraph breaks
- Professional presentation suitable for publication

Return as valid JSON:
{{
  "blogContent": "Clean, well-formatted markdown blog with proper headings and NO code blocks",
  "summary": "2-3 sentence summary of the blog",  
  "keywords": ["keyword1", "keyword2", "keyword3", "keyword4", "keyword5", "keyword6", "keyword7", "keyword8"]
}}

CRITICAL: Ensure the blogContent is clean markdown suitable for web display with NO technical formatting.""",
            expected_output="Valid JSON with clean, readable blogContent and keywords",
            agent=self.stylist
        )
        self.blog_crew = Crew(
            agents=[self.researcher, self.writer, self.stylist],
            tasks=[self.research_task, self.write_task, self.style_task],
            process="sequential",
            memory=False
        )

    def _get_writer_prompt(self):
        """Get the appropriate writer prompt based on detailed flag"""
        if self.detailed:
            return """Using the comprehensive research and subtopic structure provided in the context about "{topic}":
{context}
{previous_results}

Your task is to write an engaging, well-structured 1200-1500 word blog post about "{topic}".

**CRITICAL INSTRUCTION**: You MUST follow the subtopic structure provided in the context. Use the user-defined subtopics as the main sections of the blog post. Each subtopic should be a major heading (e.g., using `##` in Markdown).

**BLOG STRUCTURE**:
1.  **TITLE**: Create a compelling, click-worthy title that captures the blog's essence.
2.  **INTRODUCTION** (150-200 words):
    -   Start with an engaging hook (a question, a surprising fact, or a compelling statement).
    -   Briefly introduce the main subject.
    -   Preview what readers will learn, mentioning the key themes from the subtopics.
3.  **MAIN BODY (structured by user subtopics)**:
    -   Create a section for each subtopic provided in the `{context}`.
    -   The title of each subtopic should be the heading for that section.
    -   Elaborate on each subtopic using the provided research data, facts, and details.
    -   Ensure each section is 200-300 words long.
4.  **CONCLUSION** (100-150 words):
    -   Summarize the key takeaways from the blog post.
    -   Reiterate the most significant contributions or points.
    -   End with an inspiring or thought-provoking final statement.

**WRITING STYLE REQUIREMENTS**:
-   Write in an engaging, conversational tone (not academic).
-   Use storytelling elements to make the content interesting and memorable.
-   Incorporate specific facts, dates, numbers, and details from the research.
-   Ensure smooth transitions between sections to create a cohesive narrative.
-   Avoid a dry, list-like academic writing style.

**SPECIFIC DETAILS TO INCLUDE**:
-   Exact names, positions, institutions, and dates from the research.
-   Specific achievements, publications, or projects.
-   Verifiable numbers, statistics, or measurable impacts.
-   Quotes or notable statements if available in the research.

Your final output should be a feature-article-style blog post that is both engaging and deeply informative, structured precisely according to the user's chosen subtopics."""
        else:
            return """Using ONLY the research data provided about "{topic}":
{context}
{previous_results}

Write a concise, factual 600-800 word blog post about "{topic}" that sticks STRICTLY to the available research data. DO NOT add any information, speculation, or "extra masala" that is not explicitly supported by the research sources.

**TITLE**: Create a clear, descriptive title

**INTRODUCTION** (80-100 words):
- Briefly introduce the topic based on research data
- State what the blog will cover from the available information

**MAIN CONTENT** (3-4 sections, 100-150 words each):
Focus ONLY on verified information from research sources:

1. **Key Facts & Background**:
   - Report only factual information found in research
   - Include specific dates, names, and verifiable details
   - Avoid any speculation or assumptions

2. **Important Details & Achievements**:
   - List concrete achievements and milestones from research
   - Include measurable impacts and statistics if available
   - Stick to documented information only

3. **Current Status & Impact**:
   - Report current situation based on research data
   - Include any documented impacts or contributions
   - Avoid future predictions or speculations

**CONCLUSION** (50-80 words):
- Summarize only the verified information covered
- End with key takeaways from the research data

CRITICAL REQUIREMENTS:
- Use ONLY information from the provided research data
- DO NOT add creative content, speculation, or "extra masala"
- If research data is limited, keep the blog correspondingly brief
- Include specific facts, dates, and verifiable details
- Maintain factual, journalistic tone
- Length: 600-800 words maximum
- Focus on accuracy over engagement

This should read like a factual summary, not a creative feature article."""

    def clean_blog_formatting(self, content):
        """Clean up blog content formatting for better UI display"""
        if not content:
            return content
            
        # Remove code blocks and JSON formatting
        content = re.sub(r'```json\s*\n?', '', content)
        content = re.sub(r'```\s*\n?', '', content)
        content = re.sub(r'`([^`]+)`', r'\1', content)  # Remove inline code formatting
        
        # Clean up excessive markdown
        content = re.sub(r'#{4,}', '###', content)  # Max 3 levels of headings
        content = re.sub(r'\*{3,}', '**', content)  # Remove triple+ asterisks
        
        # Ensure proper spacing
        content = re.sub(r'\n{3,}', '\n\n', content)  # Max 2 line breaks
        content = re.sub(r'[ \t]+\n', '\n', content)  # Remove trailing spaces
        
        # Clean up any remaining JSON-like formatting
        content = re.sub(r'{\s*"[^"]*":\s*"', '', content)
        content = re.sub(r'"\s*}', '', content)
        
        return content.strip()

    def _get_cache_file_path(self, topic):
        """Get the cache file path for a topic"""
        import hashlib
        # Normalize topic for consistent caching (lowercase, strip whitespace)
        normalized_topic = topic.lower().strip()
        # Create a safe filename from the topic
        safe_topic = re.sub(r'[^\w\s-]', '', normalized_topic).strip()
        safe_topic = re.sub(r'[-\s]+', '_', safe_topic)
        # Create a hash to handle long topics and ensure uniqueness
        topic_hash = hashlib.md5(normalized_topic.encode()).hexdigest()[:8]
        cache_filename = f"blog_cache_{safe_topic}_{topic_hash}.json"
        cache_dir = os.path.join(os.path.dirname(__file__), '..', 'temp')
        os.makedirs(cache_dir, exist_ok=True)
        file_path = os.path.join(cache_dir, cache_filename)
        print(f"🔍 Cache file path for topic '{topic}' -> '{file_path}'")
        return file_path

    def _save_research_to_cache(self, topic, research_data):
        """Save research data to a temporary cache file"""
        try:
            cache_file_path = self._get_cache_file_path(topic)
            with open(cache_file_path, 'w', encoding='utf-8') as f:
                json.dump(research_data, f, ensure_ascii=False, indent=2)
            print(f"� SUCCESS: Cached research data to file: {cache_file_path}")
            print(f"💾 Cached data size: {len(str(research_data))} characters")
            return cache_file_path
        except Exception as e:
            print(f"❌ Failed to save research data to cache: {e}")
            return None

    def _find_similar_cache_files(self, topic):
        """Find cache files for similar topics"""
        try:
            cache_dir = os.path.join(os.path.dirname(__file__), '..', 'temp')
            if not os.path.exists(cache_dir):
                return []
            
            # Get all cache files
            cache_files = [f for f in os.listdir(cache_dir) if f.startswith('blog_cache_')]
            
            # Normalize search topic
            normalized_topic = topic.lower().strip()
            search_words = set(normalized_topic.split())
            
            # Find files with matching words
            similar_files = []
            for cache_file in cache_files:
                # Extract topic from filename (remove blog_cache_ prefix and hash suffix)
                file_topic = cache_file.replace('blog_cache_', '').rsplit('_', 1)[0]
                file_topic = file_topic.replace('_', ' ')
                file_words = set(file_topic.split())
                
                # Calculate word overlap
                common_words = search_words.intersection(file_words)
                if common_words:
                    similarity = len(common_words) / len(search_words.union(file_words))
                    similar_files.append((cache_file, file_topic, similarity))
            
            # Sort by similarity
            similar_files.sort(key=lambda x: x[2], reverse=True)
            return similar_files
            
        except Exception as e:
            print(f"❌ Error finding similar cache files: {e}")
            return []

    def _load_research_from_cache(self, topic):
        """Load research data from cache file"""
        try:
            # First try direct cache file path
            cache_file_path = self._get_cache_file_path(topic)
            if os.path.exists(cache_file_path):
                with open(cache_file_path, 'r', encoding='utf-8') as f:
                    research_data = json.load(f)
                print(f"⚡ SUCCESS: Loaded cached research data from file: {cache_file_path}")
                print(f"⚡ Cached data size: {len(str(research_data))} characters")
                return research_data
            
            # Try cache index lookup
            normalized_topic = topic.lower().strip()
            if hasattr(self, 'cache_index') and normalized_topic in self.cache_index:
                cache_info = self.cache_index[normalized_topic]
                cache_dir = os.path.dirname(cache_file_path)
                indexed_cache_path = os.path.join(cache_dir, cache_info['cache_file'])
                if os.path.exists(indexed_cache_path):
                    with open(indexed_cache_path, 'r', encoding='utf-8') as f:
                        research_data = json.load(f)
                    print(f"⚡ SUCCESS: Loaded cached research data via index: {indexed_cache_path}")
                    print(f"⚡ Original topic: '{cache_info['original_topic']}'")
                    print(f"⚡ Cached data size: {len(str(research_data))} characters")
                    return research_data
            
            print(f"⚠️ No exact cache file found: {cache_file_path}")
            
            # Try to find similar cache files
            similar_files = self._find_similar_cache_files(topic)
            if similar_files:
                print(f"🔍 Found {len(similar_files)} similar cache files:")
                for cache_file, file_topic, similarity in similar_files[:3]:  # Show top 3
                    print(f"  - {cache_file} (topic: '{file_topic}', similarity: {similarity:.2f})")
                
                # Use the most similar file if similarity is high enough
                best_match = similar_files[0]
                if best_match[2] > 0.5:  # 50% similarity threshold
                    cache_dir = os.path.dirname(cache_file_path)
                    similar_cache_path = os.path.join(cache_dir, best_match[0])
                    print(f"⚡ Using similar cache file: {similar_cache_path}")
                    with open(similar_cache_path, 'r', encoding='utf-8') as f:
                        research_data = json.load(f)
                    print(f"⚡ Loaded similar cached data size: {len(str(research_data))} characters")
                    return research_data
            else:
                # List available cache files for debugging
                cache_dir = os.path.dirname(cache_file_path)
                if os.path.exists(cache_dir):
                    cache_files = [f for f in os.listdir(cache_dir) if f.startswith('blog_cache_')]
                    print(f"🔍 Available cache files: {cache_files}")
            return None
        except Exception as e:
            print(f"❌ Failed to load research data from cache: {e}")
            return None

    def _delete_research_cache(self, topic):
        """Delete the research cache file after successful blog generation"""
        try:
            cache_file_path = self._get_cache_file_path(topic)
            if os.path.exists(cache_file_path):
                os.remove(cache_file_path)
                print(f"🧹 SUCCESS: Deleted research cache file: {cache_file_path}")
                return True
            else:
                print(f"⚠️ Cache file not found for deletion: {cache_file_path}")
                return False
        except Exception as e:
            print(f"❌ Failed to delete research cache file: {e}")
            return False

    def generate_research_based_subtopics(self, topic):
        """Generate subtopics based on cached research data from JSON file (uses existing cache or creates new one)"""
        try:
            # First, do research on the topic using Google Custom Search
            print(f"� Researching '{topic}' to generate intelligent subtopics...")
            # First, try to load existing research data from cache
            print(f"📄 Checking for cached research data for '{topic}'...")
            research_data = self._load_research_from_cache(topic)
            
            if research_data:
                print(f"⚡ Using existing cached research data for '{topic}' - NO API calls needed!")
                # Get the cache file path for this topic
                cache_hash = hashlib.md5(topic.lower().encode()).hexdigest()[:8]
                cache_file_path = os.path.join(self.temp_dir, f"blog_cache_{topic.replace(' ', '_')}_{cache_hash}.json")
            else:
                # Only do new research if no cache exists
                print(f"🔍 No cached data found. Researching '{topic}' to generate intelligent subtopics...")
                research_data = self.researcher_tool.research_topic(topic)
                # STORE the research data in a temporary file for later use in blog generation
                cache_file_path = self._save_research_to_cache(topic, research_data)
            
            # Also store in session as fallback (but file-based is primary)
            if self.session:
                self.session['cached_research_data'] = research_data
                self.session['cache_file_path'] = cache_file_path
                print(f"💾 BACKUP: Also cached research data in session")
            else:
                self.cached_research_data = research_data
                self.cache_file_path = cache_file_path
                print(f"💾 BACKUP: Also cached research data in instance")
            
            # Create an agent specifically for subtopic generation
            subtopic_agent = Agent(
                role="Expert Content Strategist and Research Analyst",
                goal="Analyze research data and generate comprehensive, engaging subtopics for blog content",
                backstory="""You are an expert content strategist with extensive experience in creating compelling blog structures. You excel at analyzing research data and identifying the most important, interesting, and engaging aspects of any topic. You understand what readers want to know and can create subtopics that provide comprehensive coverage while maintaining reader interest.""",
                verbose=True,
                allow_delegation=False,
                llm="gemini/gemini-2.0-flash"
            )
            
            # Generate research context
            research_context = ""
            if research_data and research_data.get('content'):
                research_context = f"\n\nRESEARCH DATA FROM GOOGLE CUSTOM SEARCH:\n{research_data.get('content', '')}"
                
                if research_data.get('research_summary'):
                    summary = research_data['research_summary']
                    research_context += f"\n\nRESEARCH SUMMARY:\n- Total sources analyzed: {summary.get('total_sources', 0)}\n- Google search results: {summary.get('google_results', 0)}"
            
            # Create a comprehensive prompt for subtopic generation
            subtopic_prompt = f"""Based on comprehensive research about "{topic}", generate 8 intelligent, engaging subtopics for a blog post.

            RESEARCH CONTEXT:{research_context}

            REQUIREMENTS:
            1. Generate exactly 8 subtopics that cover different aspects of {topic}
            2. Each subtopic should be specific, engaging, and informative
            3. Subtopics should flow logically and tell a complete story about {topic}
            4. Use the research data to ensure subtopics cover the most important and interesting aspects
            5. Make subtopics actionable and valuable to readers
            6. Avoid generic or overly broad subtopics

            FORMAT YOUR RESPONSE AS A JSON ARRAY:
            [
            {{"title": "Specific Subtopic Title", "description": "Brief explanation of what this section will cover based on research"}},
            {{"title": "Another Specific Subtopic", "description": "Brief explanation based on research data"}}
            ]

            EXAMPLES OF GOOD SUBTOPICS (adapt to your topic):
            - For a person: "Early Life and Formative Experiences", "Career Breakthrough Moments", "Major Achievements and Awards", "Current Projects and Impact", "Personal Philosophy and Values", "Challenges Overcome", "Legacy and Future Vision", "Lesser-Known Facts and Insights"

            - For a technology: "How [Technology] Actually Works", "Real-World Applications and Success Stories", "Benefits and Advantages", "Current Limitations and Challenges", "Latest Developments and Updates", "Future Potential and Trends", "Comparison with Alternatives", "Getting Started Guide"

            - For a concept: "Understanding the Basics", "Historical Development and Evolution", "Key Principles and Components", "Practical Applications", "Benefits and Impact", "Common Misconceptions", "Current Trends and Future", "How to Apply This Knowledge"

            Generate 8 research-backed subtopics for "{topic}" that will create an engaging, comprehensive blog post.

            IMPORTANT: Return ONLY the JSON array, no additional text or formatting."""

            try:
                response = subtopic_agent.execute(subtopic_prompt, research_context)
                
                # Clean and parse the response
                response = response.strip()
                
                # Find JSON array in response
                start_idx = response.find('[')
                end_idx = response.rfind(']')
                
                if start_idx != -1 and end_idx != -1:
                    json_str = response[start_idx:end_idx+1]
                    subtopics = json.loads(json_str)
                    
                    # Validate the subtopics format
                    if isinstance(subtopics, list) and len(subtopics) >= 6:
                        validated_subtopics = []
                        for subtopic in subtopics[:8]:  # Take max 8
                            if isinstance(subtopic, dict) and 'title' in subtopic:
                                validated_subtopics.append({
                                    'title': str(subtopic['title']).strip(),
                                    'description': str(subtopic.get('description', '')).strip()
                                })
                        
                        if len(validated_subtopics) >= 6:
                            print(f"✅ Generated {len(validated_subtopics)} research-based subtopics")
                            return validated_subtopics
                
                print("⚠️ AI response format invalid, using enhanced fallback")
                
            except json.JSONDecodeError as e:
                print(f"⚠️ JSON parsing failed: {e}, using enhanced fallback")
            except Exception as e:
                print(f"⚠️ Subtopic generation error: {e}, using enhanced fallback")
        
        except Exception as e:
            print(f"⚠️ Research failed: {e}, using basic fallback")
            research_data = None
        
        # Enhanced fallback with topic-specific intelligence
        print("🔄 Generating intelligent fallback subtopics...")
        
        # Analyze topic to determine type and generate appropriate subtopics
        topic_lower = topic.lower()
        
        if any(keyword in topic_lower for keyword in ['person', 'biography', 'life of', 'about']):
            # Person-focused subtopics
            fallback_subtopics = [
                {"title": f"Early Life and Background of {topic}", "description": "Exploring the formative years and early influences"},
                {"title": f"Career Journey and Major Milestones", "description": "Key career developments and breakthrough moments"},
                {"title": f"Notable Achievements and Recognition", "description": "Awards, accomplishments, and significant contributions"},
                {"title": f"Current Role and Recent Projects", "description": "Present-day activities and ongoing initiatives"},
                {"title": f"Personal Philosophy and Values", "description": "Core beliefs and principles that guide their work"},
                {"title": f"Impact and Influence on Others", "description": "How they've affected their field and inspired others"},
                {"title": f"Challenges Overcome and Lessons Learned", "description": "Obstacles faced and wisdom gained from experiences"},
                {"title": f"Legacy and Future Vision", "description": "Long-term impact and aspirations for the future"}
            ]
        elif any(keyword in topic_lower for keyword in ['technology', 'software', 'app', 'platform', 'tool', 'system']):
            # Technology-focused subtopics
            fallback_subtopics = [
                {"title": f"Introduction to {topic}", "description": "Overview and fundamental concepts"},
                {"title": f"How {topic} Actually Works", "description": "Technical workings and core mechanisms"},
                {"title": f"Key Features and Capabilities", "description": "Main functionalities and what makes it unique"},
                {"title": f"Real-World Applications and Use Cases", "description": "Practical implementations and success stories"},
                {"title": f"Benefits and Advantages", "description": "Value propositions and competitive advantages"},
                {"title": f"Current Limitations and Challenges", "description": "Known issues and areas for improvement"},
                {"title": f"Latest Updates and Future Developments", "description": "Recent changes and roadmap ahead"},
                {"title": f"Getting Started with {topic}", "description": "Practical guide for beginners and implementation tips"}
            ]
        else:
            # General topic subtopics
            fallback_subtopics = [
                {"title": f"Understanding {topic}: A Complete Overview", "description": "Comprehensive introduction and key concepts"},
                {"title": f"The History and Evolution of {topic}", "description": "Origins, development, and how it has changed over time"},
                {"title": f"Key Components and Core Principles", "description": "Essential elements and fundamental rules"},
                {"title": f"Practical Applications in Today's World", "description": "Real-world uses and current implementations"},
                {"title": f"Benefits, Advantages, and Positive Impact", "description": "Value and positive effects on society or individuals"},
                {"title": f"Common Challenges and How to Address Them", "description": "Typical problems and effective solutions"},
                {"title": f"Current Trends and Future Outlook", "description": "What's happening now and what to expect next"},
                {"title": f"Getting Involved: Next Steps and Resources", "description": "How to learn more and take action"}
            ]
        
        print(f"✅ Generated {len(fallback_subtopics)} intelligent fallback subtopics")
        return fallback_subtopics

    def interview_step(self, topic, user_answer=None, selected_subtopics=None, custom_subtopic=None):
        """Conduct interview step with subtopic selection workflow"""
        
        # Initialize session if needed
        if "conversation" not in self.session:
            self.session["conversation"] = []
            self.session["topic"] = topic
            print(f"🔄 Initialized session for new topic: {topic}")
            # Clear any old cached research data when starting a new topic
            if 'cached_research_data' in self.session:
                print("🧹 Clearing old cached research data for new topic")
                del self.session['cached_research_data']
        else:
            print(f"🔄 Using existing session. Keys: {list(self.session.keys())}")
            print(f"🔄 Cached data exists: {'cached_research_data' in self.session}")
        
        # Handle different conversation stages
        if not hasattr(self, 'interview_stage'):
            self.interview_stage = 'subtopic_selection'
        
        if self.interview_stage == 'subtopic_selection':
            # Generate or return subtopics for selection
            if not hasattr(self, 'available_subtopics'):
                print(f"🎯 Generating research-based subtopics for '{topic}'...")
                self.available_subtopics = self.generate_research_based_subtopics(topic)
            
            # Handle subtopic selection/customization
            if selected_subtopics is not None:
                # Store selected and customized subtopics
                self.selected_subtopics = selected_subtopics
                print(f"✅ User selected {len(selected_subtopics)} subtopics")
                
                # Skip questions stage and go directly to completion
                self.interview_stage = 'complete'
                self.user_answers = []  # Initialize empty answers since we're skipping questions
                
                return {
                    'stage': 'complete',
                    'message': 'Ready to generate your blog with the selected subtopics!',
                    'selected_subtopics': self.selected_subtopics,
                    'is_final': True
                }
            
            # Return subtopics for user selection
            return {
                'stage': 'subtopic_selection',
                'subtopics': self.available_subtopics,
                'message': f'Based on research about "{topic}", here are suggested subtopics for your blog. You can edit, delete, add, or reorder them as needed.',
                'topic': topic,
                'is_final': False
            }
        
        elif self.interview_stage == 'questions':
            # Handle user answer if provided
            if user_answer is not None and user_answer.strip():
                self.user_answers.append({
                    'question': self.questions[self.current_question_index],
                    'answer': user_answer,
                    'question_number': self.current_question_index + 1
                })
                
                # Move to next question
                self.current_question_index += 1
            
            # Check if we have more questions
            if self.current_question_index < len(self.questions):
                return {
                    'stage': 'question',
                    'question': self.questions[self.current_question_index],
                    'question_number': self.current_question_index + 1,
                    'total_questions': len(self.questions),
                    'selected_subtopics': getattr(self, 'selected_subtopics', []),
                    'is_final': self.current_question_index == len(self.questions) - 1
                }
            else:
                # Interview complete
                self.interview_stage = 'complete'
                return {
                    'stage': 'complete',
                    'message': 'Interview completed! You can now generate your blog.',
                    'answers_collected': len(self.user_answers),
                    'selected_subtopics': getattr(self, 'selected_subtopics', []),
                    'is_final': True
                }
        
        elif self.interview_stage == 'complete':
            return {
                'stage': 'complete',
                'message': 'Interview already completed! You can generate your blog.',
                'answers_collected': len(getattr(self, 'user_answers', [])),
                'selected_subtopics': getattr(self, 'selected_subtopics', []),
                'is_final': True
            }
        
        else:
            # Reset if something went wrong
            self.interview_stage = 'subtopic_selection'
            return self.interview_step(topic)

    def generate_blog(self, research_data=None):
        topic = self.session.get("topic")
        conversation = self.session.get("conversation", [])
        
        # Get selected subtopics and user answers
        selected_subtopics = getattr(self, 'selected_subtopics', [])
        user_answers = getattr(self, 'user_answers', [])
        
        # Extract user preferences from conversation and answers
        user_preferences = ""
        for msg in conversation:
            if msg["role"] == "user":
                user_preferences += f" {msg['content']}"
        
        # Add answers to user preferences
        for answer in user_answers:
            user_preferences += f" {answer['answer']}"

        try:
            # Step 1: Use provided research data or load from file-based cache
            if research_data:
                print(f"⚡ Using provided research data for INSTANT blog generation!")
            else:
                # Primary: Try to load from file-based cache
                research_data = self._load_research_from_cache(topic)
                
                if research_data:
                    print(f"⚡ Using cached research data from FILE - INSTANT blog generation!")
                else:
                    # Fallback 1: Try session-based cache
                    if self.session and 'cached_research_data' in self.session:
                        print(f"⚡ Using cached research data from session - INSTANT blog generation!")
                        research_data = self.session['cached_research_data']
                    # Fallback 2: Try instance-based cache
                    elif hasattr(self, 'cached_research_data') and self.cached_research_data:
                        print(f"⚡ Using cached research data from instance - INSTANT blog generation!")
                        research_data = self.cached_research_data
                    else:
                        print(f"❌ ERROR: No research data available! This should not happen during blog generation.")
                        return {"error": "No research data available. Please regenerate subtopics first."}
            
            # Step 2: Create subtopic structure for the blog
            subtopic_structure = ""
            valid_subtopics = [sub for sub in selected_subtopics if sub.get('title') and sub['title'].strip()]
            if valid_subtopics:
                subtopic_structure = "\n\nSELECTED SUBTOPICS TO COVER:\n"
                for i, subtopic in enumerate(valid_subtopics, 1):
                    subtopic_structure += f"{i}. {subtopic['title']}"
                    if subtopic.get('description'):
                        subtopic_structure += f" - {subtopic['description']}"
                    subtopic_structure += "\n"
                subtopic_structure += "\nStructure the blog post to cover these subtopics in order, using them as main sections or headings.\n"
            else:
                subtopic_structure = "\n\nNo valid subtopics provided. Structure the blog as a general overview.\n"
            
            # Step 3: Create enhanced context with research data and subtopics
            enhanced_context = f"""Create an exceptional, research-backed blog post about: {topic}

RESEARCH DATA AVAILABLE:
{research_data.get('content', '')}

{subtopic_structure}

USER CUSTOMIZATION:
{user_preferences if user_preferences else 'Create comprehensive coverage of the topic'}

BLOG REQUIREMENTS:
- Use the research data to provide accurate, specific information
- Structure the blog according to the selected subtopics (if provided)
- Include facts, statistics, and verified details from authoritative sources
- Structure as a professional, engaging blog post (1000+ words)
- Add specific examples, case studies, and real-world applications
- Use expert-level insights while remaining accessible
- Include proper headings and subheadings for readability
- Ensure all claims are accurate and supportable
- Add actionable advice and practical takeaways

TARGET AUDIENCE: Educated readers seeking comprehensive, accurate information
TONE: Professional yet engaging, authoritative but accessible
LENGTH: 1000-1500 words with proper structure"""

            # Step 3: Recreate write_task with correct prompt based on detailed flag
            self.write_task = Task(
                description=self._get_writer_prompt(),
                expected_output="An engaging, well-structured blog post with narrative flow and specific details",
                agent=self.writer
            )
            
            # Create a streamlined crew WITHOUT research_task since we have cached data
            # This eliminates redundant Google Custom Search API calls
            print("📄 Using cached research data from JSON file...")
            self.blog_crew = Crew(
                agents=[self.writer, self.stylist],  # Only writer and stylist needed
                tasks=[self.write_task, self.style_task],  # Skip research_task
                process="sequential",
                memory=False
            )

            # Execute blog generation using ONLY cached research data
            print("✍️ Generating blog content from cached research...")
            result = self.blog_crew.kickoff(inputs={
                "topic": topic,
                "context": enhanced_context,
                "research_content": research_data.get('content', '')  # Pass research content directly
            })
            
            raw_output = result.raw if hasattr(result, "raw") else str(result)
            
            # More aggressive JSON cleaning
            clean_json = re.sub(r"```json\n|\n```|```", "", raw_output).strip()
            
            # Remove any text before the first { and after the last }
            start_idx = clean_json.find('{')
            end_idx = clean_json.rfind('}')
            
            if start_idx != -1 and end_idx != -1:
                clean_json = clean_json[start_idx:end_idx+1]
            
            try:
                data = json.loads(clean_json)
                # Ensure all required fields exist
                if not isinstance(data.get('blogContent'), str):
                    raise ValueError("Invalid blogContent")
                if not isinstance(data.get('summary'), str):
                    data['summary'] = f"A comprehensive, research-backed guide about {topic}"
                if not isinstance(data.get('keywords'), list):
                    data['keywords'] = [topic.lower(), "guide", "research", "facts", "expert analysis"]
                
                # Clean up the blog content formatting
                data['blogContent'] = self.clean_blog_formatting(data['blogContent'])
                
                # DO NOT add source attribution to visible content
                # Sources are kept internal for research accuracy only
                    
            except (json.JSONDecodeError, ValueError):
                # If JSON parsing fails, create a manual response without research sources
                cleaned_content = self.clean_blog_formatting(f"# {topic}\n\n{raw_output}")
                data = {
                    "blogContent": cleaned_content,
                    "summary": f"A comprehensive, research-backed guide about {topic}",
                    "keywords": [topic.lower(), "guide", "research", "facts", "expert analysis"]
                }
                
        except Exception as e:
            print(f"❌ Error in research-backed generation: {str(e)}")
            # Fallback to basic generation
            try:
                basic_context = f"Create a detailed, informative blog post about {topic}. User preferences: {user_preferences}"
                result = self.blog_crew.kickoff(inputs={
                    "topic": topic,
                    "context": basic_context
                })
                raw_output = result.raw if hasattr(result, "raw") else str(result)
                data = {
                    "blogContent": f"# {topic}\n\n{raw_output}",
                    "summary": f"A comprehensive guide about {topic}",
                    "keywords": [topic.lower(), "guide", "tips", "tutorial", "blog"]
                }
            except:
                data = {
                    "blogContent": f"# Error Generating Blog\n\nSorry, there was an error generating your blog about {topic}. Please try again.",
                    "summary": "Error generating blog",
                    "keywords": ["error"]
                }

        # Clean up session and cache files after successful generation
        self.session.clear()
        
        # Delete the research cache file after successful blog generation
        if topic:
            self._delete_research_cache(topic)
            print("🧹 Cleaned up cached research data after successful blog generation")
        
        print("✅ Blog generation completed!")
        return data

# Note: blog_generator instances should be created with session when needed
# blog_generator = InterviewBlogGenerator()  # Removed - causes import error


@app.route("/quick-generate", methods=["POST"])
def quick_generate():
    """Generate detailed, research-backed blog directly without interview - for faster results"""
    try:
        data = request.get_json()
        topic = data.get("topic")
        additional_info = data.get("info", "")
        detailed = data.get("detailed", True)  # Default to True for backward compatibility
        
        if not topic:
            return jsonify({"error": "Topic is required"}), 400
        
        # Create generator instance with detailed flag
        generator = InterviewBlogGenerator(detailed=detailed, session=session)
        
        # Check if we have cached research data first
        research_data = generator._load_research_from_cache(topic)
        
        if research_data:
            print(f"⚡ Found cached research data for '{topic}' - INSTANT blog generation!")
        else:
            # Research the topic for accuracy
            print(f"🔍 Quick research for: {topic}")
            research_data = generator.researcher_tool.research_topic(topic)
            
            if research_data:
                # Cache the research data for future use
                generator._save_research_to_cache(topic, research_data)
            else:
                research_data = {"sources": [], "content": f"General information about {topic}"}
        
        # Create enhanced context for quick generation with research data
        if detailed:
            context = f"""Create a detailed, expert-level blog post about: {topic}

RESEARCH DATA AVAILABLE:
{research_data.get('content', '')}

REQUIREMENTS:
- Use research data to provide accurate, specific information with facts and statistics
- Write as a subject matter expert with deep knowledge of {topic}
- Provide specific, actionable information rather than generic advice
- Include real-world examples, case studies, or practical scenarios
- Use appropriate industry terminology and concepts
- Make it comprehensive but accessible
- Include step-by-step guidance where applicable
- Add tables, lists, or structured information when relevant
- Ensure all claims are accurate and supportable

Additional user requirements: {additional_info if additional_info else 'None - cover the topic comprehensively with research-backed information'}

Target length: 1000-1200 words with proper structure, formatting, and research-backed accuracy."""
        else:
            context = f"""Create a concise, factual blog post about: {topic}

RESEARCH DATA AVAILABLE:
{research_data.get('content', '')}

REQUIREMENTS:
- Use ONLY the research data provided - DO NOT add any information not in the research
- Stick strictly to facts, dates, and verifiable information from the sources
- Write in a journalistic, factual tone without creative embellishment
- Keep it concise and focused on the available data
- Include specific facts, statistics, and details from research sources
- Avoid speculation, predictions, or "extra masala"
- If research data is limited, keep the blog correspondingly brief

Additional user requirements: {additional_info if additional_info else 'None - stick to research data only'}

Target length: 600-800 words maximum, focused on facts from research data."""
        
        result = generator.blog_crew.kickoff(inputs={
            "topic": topic,
            "context": context
        }, research_data=research_data)
        
        raw_output = result.raw if hasattr(result, "raw") else str(result)
        clean_json = re.sub(r"```json\n|\n```|```", "", raw_output).strip()
        
        # More aggressive JSON cleaning
        start_idx = clean_json.find('{')
        end_idx = clean_json.rfind('}')
        
        if start_idx != -1 and end_idx != -1:
            clean_json = clean_json[start_idx:end_idx+1]
        
        try:
            data = json.loads(clean_json)
            # Ensure all required fields exist
            if not isinstance(data.get('blogContent'), str):
                raise ValueError("Invalid blogContent")
            if not isinstance(data.get('summary'), str):
                data['summary'] = f"A comprehensive, research-backed guide about {topic}"
            if not isinstance(data.get('keywords'), list):
                data['keywords'] = [topic.lower(), "guide", "research", "facts", "expert analysis"]
            
            # Clean up the blog content formatting
            data['blogContent'] = generator.clean_blog_formatting(data['blogContent'])
            
            # Delete the research cache file after successful blog generation
            generator._delete_research_cache(topic)
            print("🧹 Cleaned up cached research data after successful quick blog generation")
                
        except (json.JSONDecodeError, ValueError):
            # Clean fallback without research sources
            cleaned_content = generator.clean_blog_formatting(f"# {topic}\n\n{raw_output}")
            data = {
                "blogContent": cleaned_content,
                "summary": f"A comprehensive, research-backed guide about {topic}",
                "keywords": [topic.lower(), "guide", "research", "facts", "expert analysis"]
            }
            
            # Delete the research cache file after successful blog generation (even for fallback)
            generator._delete_research_cache(topic)
            print("🧹 Cleaned up cached research data after successful quick blog generation (fallback)")
        
        print("✅ Quick research-backed blog generated!")
        return jsonify(data)
        
    except Exception as e:
        print(f"❌ Error in quick generate: {str(e)}")
        return jsonify({
            "blogContent": f"# Error\n\nError generating blog: {str(e)}",
            "summary": "Error generating blog",
            "keywords": ["error"]
        }), 500


@app.route("/youtube-generate", methods=["POST"])
def youtube_generate():
    """
    Robust YouTube blog generation endpoint using the new robust function
    Handles all edge cases and always returns a proper response
    """
    try:
        # Get request data
        data = request.json if request.json else {}
        youtube_url = data.get("youtubeUrl", "").strip()
        additional_context = data.get("additionalContext", "").strip()
        detailed = data.get("detailed", True)  # Default to True for backward compatibility
        
        # Validate input
        if not youtube_url:
            return jsonify({
                "success": False,
                "error": "YouTube URL is required",
                "blogContent": None
            }), 400
        
        print(f"🎥 Processing YouTube video: {youtube_url} (Detailed: {detailed})")
        
        # Fallback response when YouTube generator is not available
        result = {
            'success': False,
            'error': 'YouTube blog generator is temporarily unavailable'
        }
        
        # Check if generation was successful
        if result['success']:
            # Success case - format response to match existing frontend expectations
            response_data = {
                "success": True,
                "blogContent": result['blog_content'],
                "summary": f"Blog generated from YouTube video: '{result['video_info']['title']}' by {result['video_info']['author']}",
                "keywords": [],  # Extract from metadata if available
                "source": {
                    "type": "YouTube Video",
                    "title": result['video_info']['title'],
                    "author": result['video_info']['author'],
                    "url": youtube_url,
                    "duration": f"{result['video_info']['duration_minutes']} minutes",
                    "views": result['video_info']['views'],
                    "transcript_available": result['generation_info']['transcript_available'],
                    "generation_method": result['generation_info']['method']
                },
                "generation_info": result['generation_info'],
                "metadata": {
                    "generated_at": result['timestamp'],
                    "method": result['generation_info']['method'],
                    "research_sources": result['generation_info'].get('research_sources', 0)
                }
            }
            
            # Save the blog to file (maintaining compatibility with existing code)
            try:
                with open("latest_youtube_blog.md", "w", encoding="utf-8") as f:
                    f.write(f"# {result['video_info']['title']}\n\n")
                    f.write(f"**Source:** YouTube Video by {result['video_info']['author']}\n")
                    f.write(f"**URL:** {youtube_url}\n")
                    f.write(f"**Duration:** {result['video_info']['duration_minutes']} minutes\n")
                    f.write(f"**Generation Method:** {result['generation_info']['method']}\n\n")
                    f.write("---\n\n")
                    f.write(result['blog_content'])
                print("💾 Blog saved to latest_youtube_blog.md")
            except Exception as save_error:
                print(f"⚠️ Warning: Could not save blog to file: {save_error}")
            
            print(f"✅ Blog generated successfully using {result['generation_info']['method']}")
            return jsonify(response_data), 200
            
        else:
            # Error case - but still return structured response
            error_response = {
                "success": False,
                "error": result['error'],
                "blogContent": None,
                "video_info": result.get('video_info', {}),
                "timestamp": result['timestamp']
            }
            
            print(f"❌ Blog generation failed: {result['error']}")
            return jsonify(error_response), 400
    
    except Exception as e:
        # Ultimate fallback for any unexpected errors
        print(f"❌ Unexpected error in YouTube endpoint: {e}")
        return jsonify({
            "success": False,
            "error": f"Server error: {str(e)}",
            "blogContent": None
        }), 500

if __name__ == "__main__":
    port = int(os.environ.get("PORT", 3001))
    print(f"🚀 Starting Flask server on http://localhost:{port}")
    print(f"✅ Using Google AI Studio API with Gemini 2.0 Flash")
    print(f"🤖 Custom CrewAI implementation - fully compatible")
    app.run(port=port, debug=True)