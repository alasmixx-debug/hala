HALA - A BAHRAINI VOICE ORDERING WEBSITE
========================================
Graduation Project (CSC409), Kingdom University, College of Information Technology
Student:    Mohammed Salah Alasmi (202210105)
Supervisor: Lilibeth Serencio Azuela
Semester:   1st semester 2026-2027

Hala is a food-delivery website where customers order by talking, like at a drive-thru.
She understands Bahraini Arabic and English, answers in a natural recorded Bahraini voice,
speaks to men and women correctly (e.g. "أبشر" / "أبشري"), switches to English by itself,
and can be taught new words by the restaurant.


HOW TO RUN (WINDOWS)
--------------------
Needed once: Python 3.11 or newer (https://www.python.org/downloads/ - tick
"Add python.exe to PATH" during setup), an internet connection, and Google Chrome or
Microsoft Edge.

1. Unzip the folder.
2. Double-click  run_hala.bat
   The first run installs what Hala needs (about one minute). Later runs start at once.
3. The browser opens http://localhost:8000 by itself.
4. Press the speaker on the red board, allow the microphone, and order, for example:
      "هلا، أبي ثنين شاورما وبيبسي"
      "I want one chicken burger and fries"
5. To stop Hala, close the black window.

macOS / Linux: run  ./run_hala.sh  in a terminal, then open http://localhost:8000

No API key is needed. Hala's understanding (keywords + taught words) and her voice
(243 recorded clips) work without any Google AI service.
The Gemini AI fallback is optional: copy .env.example to .env and add a key to turn it on.
Speech recognition uses the browser's built-in Web Speech API, so Chrome or Edge with
internet is needed for the microphone. If the microphone is not available, everything
can still be ordered by tapping the menu.


HALA'S AI (MACHINE LEARNING)
----------------------------
Model 1  Menu-word classifier: character n-grams (1-4) + Logistic Regression, trained on
         dataset/item_words.csv. Understands spellings it never saw (e.g. همبركر -> burger).
         Compared with Naive Bayes, Linear SVM and the keyword rules.
Model 2  Intent classifier: character n-grams (2-5) + Logistic Regression, trained on
         dataset/intents_train.csv (order, finish, yes, no, remove, price, menu, greeting).
Model 3  Man/woman classifier: Logistic Regression on voice pitch, trained on the testers'
         corrected answers in the database. Replaces the fixed 165 Hz rule once it has data.
Learning Every word staff teach on /teach retrains Model 1 within a second, with automatic
         misspelled copies of the word (data augmentation).

To rebuild the dataset and retrain/evaluate all models from scratch:
    python dataset_builder.py
    python train_models.py        (results are written to models/report.json)

PAGES
-----
http://localhost:8000/            Customer website: menu, cart, checkout, tracking, voice ordering
http://localhost:8000/dashboard   Restaurant dashboard: incoming orders and status updates
http://localhost:8000/teach       Teach Hala: words she missed -> choose the menu item they mean
http://localhost:8000/results     Test results: gender-detection accuracy, pitch chart, understanding
http://localhost:8000/ai          Hala's AI models: accuracy, comparisons, confusion matrix, try a sentence
http://localhost:8000/docs        Automatic API documentation (FastAPI / Swagger)


WHAT IS IN THIS FOLDER
----------------------
run_hala.bat / run_hala.sh   Launchers (create the Python environment and start the server)
main.py                      FastAPI server: menu, orders, voice understanding, teaching, statistics
matcher.py                   Bahraini/English order understanding (keywords, numbers, taught words, model)
brain.py                     Loads, uses and retrains the machine-learning models
dataset_builder.py           Builds the labelled Bahraini/English order dataset
train_models.py              Trains and evaluates the models (Naive Bayes, Logistic Regression, SVM)
models/                      The trained models and their evaluation report
ai.py                        Optional Gemini AI fallback and Gemini text-to-speech (used to create the clips)
database.py                  SQLite database tables
hala.db                      The SQLite database (created automatically if deleted)
requirements.txt             Python libraries with exact versions
.env.example                 Optional settings for the Gemini key (no key is included)
static/index.html            Customer website (Arabic/English) and Hala's voice conversation
static/dashboard.html        Restaurant dashboard
static/teach.html            Teach Hala page
static/results.html          Test results page
static/voice/001-243.mp3     Hala's recorded Bahraini voice clips (Gemini TTS, voice "Fola")
static/manifest.webmanifest, static/sw.js, static/icons/   Installable phone app (PWA)
dataset/voice_clips.csv      The sentence spoken in every voice clip
dataset/order_keywords.csv   Words Hala recognises for each menu item
dataset/number_words.csv     Arabic and English number words
dataset/database_schema.sql  Structure of every database table
dataset/item_words.csv       1,400 labelled words (menu item or not), train and unseen-spelling test split
dataset/order_sentences_*.csv  Labelled order sentences: training, unseen spellings, correct spellings
dataset/intents_*.csv        Labelled sentences for the intent model (training and test)
dataset/realistic_test.csv   Hand-written realistic sentences for a final check


MENU (prices in Bahraini dinars)
--------------------------------
1 Chicken Burger    همبرقه دياي   1.600
2 Chicken Shawarma  شاورما دياي   0.700
3 Chips             جبس           0.500
4 Pepsi             بيبسي         0.300
5 Extra Cheese      جبن إضافي     0.200
6 Extra Ketchup     كاتشب إضافي   0.100


TROUBLESHOOTING
---------------
"Python is not installed"  -> install Python and tick "Add python.exe to PATH".
Port 8000 already in use   -> close the other program or the other Hala window.
Microphone does nothing    -> use Chrome or Edge, allow the microphone, open http://localhost:8000
                              (not the file directly), and check the internet connection.
Old page shows             -> press Ctrl+F5.
