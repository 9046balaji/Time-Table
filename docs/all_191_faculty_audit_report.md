# VFSTR ACSE — Exhaustive Faculty Utilization & Workload Audit Report (All 191 Faculty)

> **Target Timetable:** Version V75 (Database ID #246)  
> **Total Faculty in Database:** 191  
> **Faculty Utilized:** 168 (88.0%)  
> **Faculty Unutilized:** 23 (12.0%)  

---

## 1. Executive Summary & Utilization Overview

| Category | Count | Percentage | Explanation |
|---|:---:|:---:|---|
| **Active & Scheduled Faculty** | **168** | **88.0%** | Assigned to theory lectures, tutorials, and practical laboratories across the 44 sections. |
| **Unscheduled Faculty** | **23** | **12.0%** | Inactive placeholders (e.g., NPTEL), duplicate corrupted import strings, or unassigned to Semester 1 courses. |
| **TOTAL IN SYSTEM** | **191** | **100.0%** | Full institutional faculty registry in PostgreSQL. |

---

## 2. Why Are 23 Faculty Members Unused (0 Hours)?

Every single unscheduled faculty member was investigated against `section_subjects` and the legacy Excel sheets:

| ID | Faculty Name in Database | Cadre / Designation | Root Cause for Zero Hours |
|:---:|---|---|---|
| `860` | **Data Structures(P):Mr. PLN Manoj Kumar** | Assistant Professor | Duplicate / corrupted entry from earlier Excel import (the canonical faculty record is scheduled!) |
| `861` | **Data Structures:(P):Mr. Bharadwaja Chepuri** | Assistant Professor | Duplicate / corrupted entry from earlier Excel import (the canonical faculty record is scheduled!) |
| `766` | **Mr Janaki Ram** | CADRE_ASST_PROF | Listed as secondary co-faculty in lab pool without primary section assignment |
| `769` | **Mr Karthik** | CADRE_ASST_PROF | Not assigned to any course in `section_subjects` (on sabbatical, research, or teaching in another department) |
| `770` | **Mr Manoj** | CADRE_ASST_PROF | Not assigned to any course in `section_subjects` (on sabbatical, research, or teaching in another department) |
| `778` | **Mr Siva Kumar** | CADRE_ASST_PROF | Not assigned to any course in `section_subjects` (on sabbatical, research, or teaching in another department) |
| `897` | **Mr. D. Karthik** | Assistant Professor | Not assigned to any course in `section_subjects` (on sabbatical, research, or teaching in another department) |
| `900` | **Mr. K Phanindra M.VISHNU VARDHAN** | Assistant Professor | Listed as secondary co-faculty in lab pool without primary section assignment |
| `901` | **Mr. K. Venkata Naga Vamsi** | Assistant Professor | Listed as secondary co-faculty in lab pool without primary section assignment |
| `801` | **Mr.Sreekar** | CADRE_ASST_PROF | Not assigned to any course in `section_subjects` (on sabbatical, research, or teaching in another department) |
| `805` | **Ms G Ishwarya** | CADRE_ASST_PROF | Not assigned to any course in `section_subjects` (on sabbatical, research, or teaching in another department) |
| `807` | **Ms Lavanya** | CADRE_ASST_PROF | Not assigned to any course in `section_subjects` (on sabbatical, research, or teaching in another department) |
| `808` | **Ms M Sravika** | CADRE_ASST_PROF | Not assigned to any course in `section_subjects` (on sabbatical, research, or teaching in another department) |
| `810` | **Ms S Triveni** | CADRE_ASST_PROF | Not assigned to any course in `section_subjects` (on sabbatical, research, or teaching in another department) |
| `811` | **Ms Thambi Rani** | CADRE_ASST_PROF | Not assigned to any course in `section_subjects` (on sabbatical, research, or teaching in another department) |
| `909` | **Ms. P Mr. Sourabh Viswakarma** | Assistant Professor | Not assigned to any course in `section_subjects` (on sabbatical, research, or teaching in another department) |
| `910` | **Ms. Sravika Morampudi** | Assistant Professor | Not assigned to any course in `section_subjects` (on sabbatical, research, or teaching in another department) |
| `843` | **NPTEL** | CADRE_ASST_PROF | Non-faculty placeholder token (external MOOC / outsourced trainer) |
| `845` | **Out Source Trainer** | CADRE_ASST_PROF | Non-faculty placeholder token (external MOOC / outsourced trainer) |
| `918` | **Pramod Chandra** | Assistant Professor | Duplicate / corrupted entry from earlier Excel import (the canonical faculty record is scheduled!) |
| `921` | **Rishitha** | Assistant Professor | Not assigned to any course in `section_subjects` (on sabbatical, research, or teaching in another department) |
| `929` | **Sk.summaya Afrin** | Assistant Professor | Not assigned to any course in `section_subjects` (on sabbatical, research, or teaching in another department) |
| `931` | **U Sriranganath** | Assistant Professor | Not assigned to any course in `section_subjects` (on sabbatical, research, or teaching in another department) |

---

## 3. Cadre-Wise Workload & Subject Breakdown (All 168 Active Faculty)

### 3.1 Professors & Academic Leadership (96 faculty)

| ID | Faculty Name | Total Hours | Raw Slots | Subjects Taught (Code, Name & Hours) | Sections Handled |
|:---:|---|:---:|:---:|---|---|
| `445` | **DR. ANKAMMA RAO MALLELA** | **25h** | 25 | **22MT107** (12h - Discrete Mathematical )<br/>**22CS208** (13h - Foundations of Informa) | II AIML-A, II AIML-H, II AIML-L, II CS-A, II CS-B, IV CSBS |
| `446` | **DR. B. N. NAVEEN KUMAR** | **25h** | 25 | **22ST203** (15h - Probability Theory and)<br/>**22CS808** (10h - Mobile Application Dev) | II AIML-D, II AIML-H, II AIML-I, II MSC(DS), III IOT |
| `447` | **DR. BANDI GURAVAIAH** | **24h** | 24 | **22ST203** (15h - Probability Theory and)<br/>**22DS801** (9h - Applied Time Series An) | II AIML-B, II AIML-G, II AIML-K, III DS-B, IV DS |
| `449` | **DR. MANIGANDAN A** | **22h** | 22 | **22MT107** (16h - Discrete Mathematical )<br/>**22TP103** (6h - Programming in C) | I BS(DS), II AIML-C, II AIML-G, II AIML-J |
| `450` | **DR. N. BHARGAVI** | **20h** | 20 | **22MT107** (12h - Discrete Mathematical )<br/>**22CS812** (8h - Data Wrangling and Vis) | II AIML-B, II AIML-F, II AIML-K, II CS-A, II CS-B |
| `452` | **DR. P. Kalpana** | **20h** | 20 | **22ST203** (20h - Probability Theory and) | I MSC(DS), II AIML-A, II AIML-F, II AIML-L |
| `892` | **M.Gopi** | **20h** | 20 | **22TP203** (20h - Advanced Coding Compet) | II AIML-B, II AIML-D, II AIML-K, II DS-A, II DS-B |
| `936` | **prasanna** | **19h** | 19 | **22TP203** (19h - Advanced Coding Compet) | II AIML-C, II AIML-L, II CS-B, II CSBS, II IOT |
| `872` | **IMRAN KHAN PATHAN** | **18h** | 18 | **22AM205** (2h - Data Engineering Found)<br/>**22TP303** (2h - CRT: Full Stack Develo)<br/>**22AM402** (4h - Text Mining)<br/>**22TP202** (6h - Data Structures using )<br/>**22AM803** (4h - Computer Vision) | II AIML-L, II DS-A, II DS-B, III AIML-A, III DS-A, III DS-B (+2 more) |
| `453` | **DR. RUSHI PRASAD SAHOO** | **17h** | 17 | **22ST203** (17h - Probability Theory and) | II AIML-C, II AIML-E, II AIML-J |
| `448` | **DR. IMTIYAZ BHATT** | **16h** | 16 | **22MT107** (12h - Discrete Mathematical )<br/>**22CS812** (4h - Data Wrangling and Vis) | II AIML-D, II AIML-E, II AIML-I, III CS |
| `456` | **Dr. Amar Jukuntla** | **16h** | 16 | **22TP101** (2h - Constitution of India)<br/>**22TP202** (10h - Data Structures using )<br/>**22AM201** (4h - Artificial Intelligenc) | I BS(DS), I MTECH(DS), II CSBS |
| `881` | **K.Nikhitha** | **16h** | 16 | **22TP202** (4h - Data Structures using )<br/>**22CS303** (12h - Web Technologies) | II AIML-A, II AIML-E, III AIML-B, III AIML-C, III AIML-E |
| `914` | **P. Girija** | **16h** | 16 | **22TP202** (4h - Data Structures using )<br/>**22CS303** (12h - Web Technologies) | II AIML-A, II AIML-E, III AIML-B, III AIML-C, III AIML-E |
| `461` | **Dr. Eva Patel** | **15h** | 15 | **22AM301** (12h - Deep Learning)<br/>**22DS801** (3h - Applied Time Series An) | III AIML-A, III AIML-B, III AIML-F, III DS-A |
| `726` | **Dr SK Satpathy** | **14h** | 14 | **22TP202** (14h - Data Structures using ) | II DS-A, II DS-B |
| `852` | **B.HIMAJA** | **14h** | 14 | **22TP202** (4h - Data Structures using )<br/>**22CS303** (4h - Web Technologies)<br/>**22TP303** (4h - CRT: Full Stack Develo)<br/>**22AM402** (2h - Text Mining) | II AIML-C, II AIML-I, III AIML-B, III IOT, IV DS |
| `869` | **G.KRISHNA PRAKASH** | **14h** | 14 | **22TP202** (8h - Data Structures using )<br/>**22AM803** (4h - Computer Vision)<br/>**22TP301** (2h - Soft Skills Laboratory) | II AIML-D, II AIML-F, II AIML-L, III AIML-E, III BS(DS), III DS-A |
| `890` | **M. YAMINI** | **14h** | 14 | **22CS203** (2h - Object-Oriented Progra)<br/>**22CS303** (12h - Web Technologies) | II AIML-D, III AIML-A, III CS, III DS-A |
| `911` | **Ms.G.Jyostna** | **14h** | 14 | **22AM810** (14h - Internet of Things) | IV AIML-B, IV AIML-D, IV CS |
| `917` | **PENDEN RUDHRA KRISHNA** | **14h** | 14 | **22TP202** (6h - Data Structures using )<br/>**22TP203** (8h - Advanced Coding Compet) | II AIML-D, II AIML-F, II AIML-G, II AIML-J |
| `923` | **S.RAMYA SRI** | **14h** | 14 | **22TP202** (2h - Data Structures using )<br/>**22AM812** (4h - Machine Learning Opera)<br/>**22AM301** (2h - Deep Learning)<br/>**22AM803** (2h - Computer Vision)<br/>**22AM402** (4h - Text Mining) | II AIML-J, III AIML-D, III AIML-E, III AIML-F, III AIML-G, IV AIML-E (+1 more) |
| `721` | **DR. G. YALAMANDA BABU** | **13h** | 13 | **22AM951** (8h - Optimization Technique)<br/>**22ST203** (5h - Probability Theory and) | II DS-A, II DS-B, II IOT |
| `851` | **B. VENKAT** | **13h** | 13 | **22CS303** (4h - Web Technologies)<br/>**22AM402** (2h - Text Mining)<br/>**22CS201** (2h - Database Management Sy)<br/>**22TP303** (4h - CRT: Full Stack Develo)<br/>**22AM204** (1h - Machine Learning) | II CS-B, III AIML-G, III CSBS, IV AIML-E, IV CS |
| `934` | **Y NAGA VYSHNAVI** | **13h** | 13 | **22AM812** (4h - Machine Learning Opera)<br/>**22AM402** (6h - Text Mining)<br/>**22TP203** (3h - Advanced Coding Compet) | II CS-A, III AIML-D, III AIML-G, IV AIML-D, IV AIML-E, IV DS |
| `859` | **D.SUPRIYA** | **12h** | 12 | **22TP202** (4h - Data Structures using )<br/>**22CS303** (4h - Web Technologies)<br/>**22MT503** (4h - Cloud and Edge AI) | I MTECH(DS), II AIML-H, II AIML-I, III AIML-A |
| `878` | **K.JAHNAVI** | **12h** | 12 | **22AM205** (2h - Data Engineering Found)<br/>**22CS203** (2h - Object-Oriented Progra)<br/>**22AM803** (4h - Computer Vision)<br/>**22AM402** (2h - Text Mining)<br/>**22CS201** (2h - Database Management Sy) | II AIML-A, II AIML-C, II CS-B, III AIML-D, III AIML-E, IV AIML-C |
| `894` | **M.VISHNU VARDHAN** | **12h** | 12 | **22AM402** (4h - Text Mining)<br/>**22TP202** (6h - Data Structures using )<br/>**22AM803** (2h - Computer Vision) | II DS-A, II DS-B, III DS-B, IV AIML-C, IV AIML-D |
| `913` | **Nune Naga Surekha** | **12h** | 12 | **22CS303** (12h - Web Technologies) | III AIML-G, III CS, III DS-A |
| `915` | **P.CHANDRIKA PADMAVATHI** | **12h** | 12 | **22CS203** (2h - Object-Oriented Progra)<br/>**22AM402** (4h - Text Mining)<br/>**22TP202** (6h - Data Structures using ) | II AIML-I, II DS-A, II DS-B, IV AIML-C, IV DS |
| `916` | **P.MOKSHAGNA** | **11h** | 11 | **22TP203** (3h - Advanced Coding Compet)<br/>**22CS303** (4h - Web Technologies)<br/>**22CS201** (2h - Database Management Sy)<br/>**22TP202** (2h - Data Structures using ) | II AIML-F, II CS-A, II CS-B, III AIML-E |
| `470` | **Dr.K.Lova Raju** | **10h** | 10 | **22AM810** (10h - Internet of Things) | IV AIML-A, IV AIML-E |
| `730` | **Dr. B. Jyostna Devi** | **10h** | 10 | **22AM402** (10h - Text Mining) | IV AIML-A, IV AIML-B |
| `850` | **B. SANGEETHA** | **10h** | 10 | **22TP202** (4h - Data Structures using )<br/>**22TP303** (4h - CRT: Full Stack Develo)<br/>**22CS201** (2h - Database Management Sy) | II AIML-C, II AIML-I, II CS-A, III AIML-B |
| `879` | **K.Leela Tapaswi** | **10h** | 10 | **22CS201** (2h - Database Management Sy)<br/>**22DS201** (2h - Foundations of Data Sc)<br/>**22TP202** (4h - Data Structures using )<br/>**22AM201** (2h - Artificial Intelligenc) | II CS-A, II DS-A, II DS-B |
| `889` | **M. Pramod Chandra** | **10h** | 10 | **22TP202** (2h - Data Structures using )<br/>**22AM301** (8h - Deep Learning) | II AIML-J, III AIML-C, III AIML-D, III AIML-E, III AIML-G |
| `893` | **M.V J NARENDRA** | **10h** | 10 | **22CS303** (4h - Web Technologies)<br/>**22CS203** (2h - Object-Oriented Progra)<br/>**22TP202** (4h - Data Structures using ) | II CS-A, II CS-B, III AIML-G |
| `896` | **Mr. Bhanu Prakash** | **10h** | 10 | **22CS203** (10h - Object-Oriented Progra) | II AIML-E, II DS-A, II DS-B |
| `904` | **Mr. VSNS Yaswanth Kommuri** | **10h** | 10 | **22AM205** (10h - Data Engineering Found) | II AIML-D, II AIML-E, II AIML-F, II AIML-G, II AIML-K |
| `924` | **SK SUMAYA AFFRIN** | **10h** | 10 | **22TP202** (4h - Data Structures using )<br/>**22CS303** (4h - Web Technologies)<br/>**22AM804** (2h - Cryptography and Netwo) | II DS-A, III DS-B, IV DS |
| `856` | **Chandrika** | **9h** | 9 | **22BD202** (5h - Foundations for Machin)<br/>**22TP202** (2h - Data Structures using )<br/>**22AM201** (2h - Artificial Intelligenc) | II BS(DS), II CS-B, II DS-B |
| `863` | **Dr. B Sai Sambasiva Rao** | **9h** | 9 | **22AM201** (4h - Artificial Intelligenc)<br/>**22CB802** (5h - IT Project Management) | III CSBS, IV CSBS |
| `873` | **J DURGA PRASAD** | **8h** | 8 | **22AM804** (4h - Cryptography and Netwo)<br/>**22CS103** (4h - IT Workshop and Tools) | I BS(DS), IV AIML-C, IV AIML-E |
| `876` | **K. Lakshmi Likhitha** | **8h** | 8 | **22CS203** (2h - Object-Oriented Progra)<br/>**22BD102** (2h - Design Thinking & Orie)<br/>**22CS303** (4h - Web Technologies) | II AIML-K, II BS(DS), III DS-A |
| `883` | **K.Sateesh Kumar** | **8h** | 8 | **22TP202** (2h - Data Structures using )<br/>**22CS303** (4h - Web Technologies)<br/>**22AM204** (2h - Machine Learning) | II AIML-J, III DS-B |
| `887` | **M SRI CHAKRAPANI** | **8h** | 8 | **22TP202** (6h - Data Structures using )<br/>**22DS801** (2h - Applied Time Series An) | II AIML-D, II AIML-F, IV DS |
| `903` | **Mr. T Leela Uma Mahesh** | **8h** | 14 | **22CS203** (14h - Object-Oriented Progra) | II AIML-D, II CSBS, II DS-B |
| `908` | **Ms. K. Sabhamini** | **8h** | 8 | **22AM205** (8h - Data Engineering Found) | II AIML-C, II AIML-D, II AIML-I, II AIML-K |
| `925` | **SK.Sameera Sultana** | **8h** | 8 | **22CS203** (6h - Object-Oriented Progra)<br/>**22AM803** (2h - Computer Vision) | II AIML-B, II AIML-E, II AIML-K, III AIML-D |
| `928` | **Sk. Salwar** | **8h** | 8 | **22TP203** (8h - Advanced Coding Compet) | II AIML-A, II AIML-I |
| `846` | **Prof P L N Varma** | **7h** | 7 | **22CS209** (7h - Mathematical Foundatio) | II CS-A, II CS-B |
| `858` | **D.Begum** | **7h** | 7 | **22AM205** (2h - Data Engineering Found)<br/>**22BD201** (5h - Data Handling and Visu) | II AIML-G, II BS(DS) |
| `868` | **G.Akhila** | **7h** | 7 | **22CT201** (2h - Environmental Studies)<br/>**22AM201** (4h - Artificial Intelligenc)<br/>**22CS816** (1h - Web and Database Secur) | I BS(DS), II DS-A, II DS-B, IV CS |
| `874` | **J. Divya** | **7h** | 7 | **22AM804** (4h - Cryptography and Netwo)<br/>**22MT504** (3h - Data Engineering Pipel) | I MTECH(DS), IV AIML-E, IV DS |
| `855` | **Baby Tejaswi** | **6h** | 6 | **22AM201** (2h - Artificial Intelligenc)<br/>**22TP303** (4h - CRT: Full Stack Develo) | II DS-A, III DS-A |
| `867` | **Francis Xavier** | **6h** | 6 | **22TP203** (6h - Advanced Coding Compet) | II AIML-H, III AIML-A |
| `891` | **M.DEV SAMPATH KUMAR** | **6h** | 6 | **22TP202** (2h - Data Structures using )<br/>**22DS201** (2h - Foundations of Data Sc)<br/>**22AM204** (2h - Machine Learning) | II AIML-A, II DS-B, III DS-B |
| `898` | **Mr. K Karthik** | **6h** | 6 | **22AM803** (4h - Computer Vision)<br/>**22AM204** (2h - Machine Learning) | III AIML-F, III AIML-G, III DS-A |
| `912` | **Ms.Jasmitha Parasa** | **6h** | 6 | **22CS203** (2h - Object-Oriented Progra)<br/>**22CS303** (4h - Web Technologies) | II AIML-K, III CS |
| `920` | **R.NAGA SUMITHRA** | **6h** | 6 | **22AM205** (2h - Data Engineering Found)<br/>**22AM803** (2h - Computer Vision)<br/>**22AM204** (2h - Machine Learning) | II AIML-A, III AIML-F, III DS-B |
| `922` | **S. Venkata Bhavani** | **6h** | 6 | **22TP202** (2h - Data Structures using )<br/>**22AM803** (4h - Computer Vision) | II AIML-E, III AIML-D, III AIML-E |
| `757` | **Dr.Aswini** | **5h** | 5 | **22MT103** (1h - Linear Algebra and Ord)<br/>**22AM202** (4h - Digital Logic and Comp) | I MSC(DS), II IOT |
| `866` | **Dr.Nirupama Bhatt** | **5h** | 5 | **22MT101** (5h - Elementary Mathematics) | I BS(DS) |
| `875` | **J.Divya.M. Francis Xavier** | **5h** | 5 | **22CB305** (5h - Usability Design and S) | IV CSBS |
| `885` | **L. GANESH** | **5h** | 5 | **22CB801** (5h - Introduction to Innova) | III CSBS |
| `905` | **Mr.K.Janaki Ram** | **5h** | 5 | **22AM810** (5h - Internet of Things) | IV AIML-C |
| `746` | **Dr. M.Nirupama Bhat** | **4h** | 4 | **22CS406** (4h - Privacy Preserving and) | IV CS |
| `758` | **Dr.M.Krishna Chennakesava Rao** | **4h** | 4 | **22TP303** (4h - CRT: Full Stack Develo) | III DS-B |
| `862` | **Dev Sampath** | **4h** | 4 | **22IK101** (2h - Indian Knowledge Syste)<br/>**22AM402** (2h - Text Mining) | I MTECH(DS), IV DS |
| `864` | **Dr. G.kalai rasi** | **4h** | 4 | **22TP303** (4h - CRT: Full Stack Develo) | III CS |
| `865` | **Dr. Sreenivas Peta** | **4h** | 4 | **22EN105** (4h - Business English Commu) | II BS(DS) |
| `877` | **K.Baby Tejaswi** | **4h** | 4 | **22DS201** (2h - Foundations of Data Sc)<br/>**22AM201** (2h - Artificial Intelligenc) | II DS-A, III CSBS |
| `882` | **K.SUSMITHA** | **4h** | 4 | **22CS203** (2h - Object-Oriented Progra)<br/>**22DS201** (2h - Foundations of Data Sc) | II AIML-G, II DS-A |
| `884` | **K.Sushmitha** | **4h** | 4 | **22AM205** (2h - Data Engineering Found)<br/>**22DS201** (2h - Foundations of Data Sc) | II AIML-I, II DS-B |
| `895` | **MAHENDRA VARMA** | **4h** | 4 | **22AM205** (2h - Data Engineering Found)<br/>**22TP202** (2h - Data Structures using ) | II AIML-A, II DS-B |
| `899` | **Mr. K Phanindra** | **4h** | 4 | **22AM205** (4h - Data Engineering Found) | II AIML-E, II AIML-F |
| `902` | **Mr. PVV Satya Surya Teja Sri Manoj** | **4h** | 4 | **22CS303** (4h - Web Technologies) | III AIML-A |
| `906` | **Ms. B. Bhavana Sreeja** | **4h** | 4 | **22CS303** (4h - Web Technologies) | III AIML-C |
| `919` | **Priya Sahithi** | **4h** | 4 | **22AM803** (2h - Computer Vision)<br/>**22AM804** (2h - Cryptography and Netwo) | III DS-B, IV DS |
| `926` | **SUNKARA DEVENDRA KUMAR** | **4h** | 4 | **22AM812** (4h - Machine Learning Opera) | III AIML-D, III AIML-G |
| `927` | **Salwar** | **4h** | 4 | **22TP203** (4h - Advanced Coding Compet) | II AIML-E |
| `932` | **V PRIYA SAHITHI** | **4h** | 4 | **22CS203** (2h - Object-Oriented Progra)<br/>**22CS201** (2h - Database Management Sy) | II AIML-G, II CS-B |
| `933` | **V. Rishitha** | **4h** | 4 | **22AM803** (2h - Computer Vision)<br/>**22TP202** (2h - Data Structures using ) | II CS-A, III AIML-G |
| `935` | **Y NEHA** | **4h** | 4 | **22TP202** (4h - Data Structures using ) | II AIML-C, II AIML-G |
| `937` | **Dr. prakash** | **4h** | 4 | **22TP303** (4h - CRT: Full Stack Develo) | III AIML-C |
| `737` | **Dr. D. Venkatesulu** | **3h** | 3 | **22AM801** (3h - Cloud Computing) | IV DS |
| `853` | **B.NAVYA** | **3h** | 3 | **22CS203** (2h - Object-Oriented Progra)<br/>**CC&CL** (1h - Cloud Computing and Cl) | II AIML-G, III CS |
| `871` | **Himaja** | **3h** | 3 | **22AM301** (2h - Deep Learning)<br/>**22AM303** (1h - Industry Interface Cou) | I MTECH(DS), III AIML-E |
| `857` | **Chandrika pamavathi** | **2h** | 2 | **CC & A** (2h - Cloud Computing and Ap) | IV DS |
| `870` | **Harya Vardhan** | **2h** | 2 | **22EN102** (2h - English Proficiency an) | I MSC(DS) |
| `880` | **K.Leela Tapaswi. Ch.Omkara Lakshmi** | **2h** | 2 | **22DS801** (2h - Applied Time Series An) | IV DS |
| `886` | **M Francis Xavier** | **2h** | 2 | **22CS816** (1h - Web and Database Secur)<br/>**22CS406** (1h - Privacy Preserving and) | IV CS |
| `888` | **M. Harya Vardhan** | **2h** | 2 | **22AM205** (2h - Data Engineering Found) | II AIML-K |
| `907` | **Ms. D. Begum Tamgellabi** | **2h** | 2 | **22CS201** (2h - Database Management Sy) | II DS-B |
| `930` | **Summaya Afrin** | **2h** | 2 | **22AM205** (2h - Data Engineering Found) | II AIML-B |
| `854` | **B.SUJITHA** | **1h** | 1 | **22TP303** (1h - CRT: Full Stack Develo) | III AIML-G |

### 3.2 Associate Professors (14 faculty)

| ID | Faculty Name | Total Hours | Raw Slots | Subjects Taught (Code, Name & Hours) | Sections Handled |
|:---:|---|:---:|:---:|---|---|
| `762` | **Mitikala Ramanjaneyulu** | **24h** | 24 | **22CS203** (16h - Object-Oriented Progra)<br/>**22AM205** (4h - Data Engineering Found)<br/>**22CS303** (4h - Web Technologies) | II AIML-B, II AIML-D, II AIML-F, II AIML-G, II AIML-L, III AIML-F |
| `767` | **Mr K Jagadeeshwar** | **20h** | 20 | **22CS303** (18h - Web Technologies)<br/>**22AM302** (2h - Inter-Disciplinary Pro) | III AIML-G, III BS(DS), III CS |
| `781` | **Mr. A.Siva Naga Rama Gopal** | **20h** | 20 | **22CS201** (18h - Database Management Sy)<br/>**22AM302** (2h - Inter-Disciplinary Pro) | II AIML-C, II AIML-F, II AIML-L, III AIML-F |
| `469` | **Dr. Sivadi Balakrishna** | **19h** | 19 | **22AM301** (14h - Deep Learning)<br/>**22AM402** (5h - Text Mining) | III AIML-A, III AIML-B, III AIML-C, III AIML-E, IV DS |
| `788` | **Mr. D. Pavan Kalyan** | **18h** | 18 | **22CS203** (12h - Object-Oriented Progra)<br/>**22AM302** (2h - Inter-Disciplinary Pro)<br/>**22CS303** (4h - Web Technologies) | II AIML-I, II AIML-J, III AIML-C, III AIML-D |
| `796` | **Mr. S. Uday Kiran** | **18h** | 18 | **22AM205** (18h - Data Engineering Found) | II AIML-B, II AIML-C, II AIML-D, II AIML-E, II AIML-F |
| `792` | **Mr. Nagendra** | **14h** | 14 | **22CS203** (14h - Object-Oriented Progra) | II AIML-I, II CS-A, II CS-B |
| `814` | **Ms. A. Chandana** | **14h** | 14 | **22CS203** (12h - Object-Oriented Progra)<br/>**22AM302** (2h - Inter-Disciplinary Pro) | II AIML-C, II AIML-H, III DS-A |
| `833` | **Ms N Pooja** | **14h** | 14 | **22CS402** (10h - Big Data Analytics)<br/>**22AM804** (4h - Cryptography and Netwo) | II MSC(DS), IV CSBS, IV DS |
| `754` | **Dr. S. Hanumantha Rao** | **4h** | 4 | **22TP303** (4h - CRT: Full Stack Develo) | III AIML-D |
| `759` | **K Supraja** | **4h** | 4 | **22TP303** (4h - CRT: Full Stack Develo) | III AIML-F |
| `789` | **Mr. K. Raja Dinesh** | **4h** | 4 | **22AM804** (4h - Cryptography and Netwo) | IV AIML-E, IV DS |
| `719` | **A. Hruday Raj** | **3h** | 3 | **22TP303** (3h - CRT: Full Stack Develo) | III AIML-E |
| `819` | **Ms. Attuluri Ramya** | **2h** | 2 | **22AM804** (2h - Cryptography and Netwo) | IV AIML-C |

### 3.3 Assistant Professors (Regular & Senior) (24 faculty)

| ID | Faculty Name | Total Hours | Raw Slots | Subjects Taught (Code, Name & Hours) | Sections Handled |
|:---:|---|:---:|:---:|---|---|
| `784` | **Mr. Bharadwaja Chepuri** | **26h** | 26 | **22TP202** (26h - Data Structures using ) | II AIML-B, II AIML-D, II AIML-F, II AIML-G |
| `727` | **Mr. P Srinivasa Rao** | **24h** | 30 | **22CS201** (30h - Database Management Sy) | II CS-A, II CSBS, II DS-A, II DS-B, II IOT |
| `834` | **Ms. Narra Bhagyalakshmi** | **24h** | 24 | **22TP202** (24h - Data Structures using ) | II AIML-K, II CS-A, II CS-B, II IOT |
| `458` | **Dr. B. Sudha Rani** | **23h** | 23 | **22AM201** (18h - Artificial Intelligenc)<br/>**22ST101** (5h - Statistics for Data Sc) | I BS(DS), II AIML-A, II AIML-B, II AIML-C, II AIML-D, II AIML-E (+1 more) |
| `466` | **Dr. Mastan Sharif** | **21h** | 21 | **22CS203** (4h - Object-Oriented Progra)<br/>**22AM201** (4h - Artificial Intelligenc)<br/>**22AM304** (10h - Fundamentals of Image )<br/>**22AM805** (3h - Data Science using Pyt) | I MSC(DS), II AIML-A, II AIML-F, II AIML-H, II DS-A, II MSC(DS) (+2 more) |
| `794` | **Mr. PLN Manoj Kumar** | **21h** | 21 | **22TP202** (21h - Data Structures using ) | I MSC(DS), II AIML-H, II AIML-I, II AIML-L |
| `831` | **Ms. K.Vyshnavi** | **21h** | 21 | **22AM803** (19h - Computer Vision)<br/>**22AM302** (2h - Inter-Disciplinary Pro) | III AIML-A, III AIML-B, III AIML-D, III AIML-G, III DS-A |
| `465` | **Dr. Jawad Ahmad Dar** | **20h** | 20 | **22AM201** (4h - Artificial Intelligenc)<br/>**22AM302** (2h - Inter-Disciplinary Pro)<br/>**22AM401** (9h - Knowledge Representati)<br/>**22CS813** (5h - Ethical Hacking) | II AIML-E, II AIML-G, III AIML-A, III CS, IV AIML-A, IV AIML-B (+1 more) |
| `821` | **Ms. D. Urlamma** | **20h** | 20 | **22AM201** (14h - Artificial Intelligenc)<br/>**22CS203** (6h - Object-Oriented Progra) | II AIML-A, II AIML-C, II AIML-D, II AIML-F, II AIML-J, II AIML-K |
| `760` | **MR. M. Komal Krishna** | **19h** | 19 | **22AM803** (17h - Computer Vision)<br/>**22AM302** (2h - Inter-Disciplinary Pro) | III AIML-C, III AIML-E, III DS-A, III DS-B |
| `799` | **Mr. Sourabh Viswakarma** | **19h** | 19 | **22CS201** (19h - Database Management Sy) | II AIML-G, II AIML-J, II BS(DS), II DS-B |
| `771` | **Mr Prajwal Santakke** | **18h** | 18 | **22CS201** (18h - Database Management Sy) | I MSC(DS), II AIML-C, II AIML-H, II CS-B |
| `828` | **Ms. I.Leela Priya** | **18h** | 18 | **22CS203** (18h - Object-Oriented Progra) | II AIML-B, II AIML-E, II AIML-K |
| `829` | **Ms. Jayamma Rodda** | **18h** | 18 | **22AM804** (16h - Cryptography and Netwo)<br/>**22AM302** (2h - Inter-Disciplinary Pro) | III DS-B, IV AIML-A, IV AIML-B, IV AIML-C, IV AIML-D, IV AIML-E |
| `839` | **Ms. Syed Reshma** | **18h** | 18 | **22CS303** (18h - Web Technologies) | III AIML-B, III AIML-C, III AIML-E |
| `786` | **Mr. Brundavanam Satya Sai** | **15h** | 15 | **22AM301** (13h - Deep Learning)<br/>**22AM302** (2h - Inter-Disciplinary Pro) | III AIML-D, III AIML-F, III AIML-G |
| `464` | **Dr. Guttikonda Prashanti** | **14h** | 14 | **22AM804** (10h - Cryptography and Netwo)<br/>**22BD301** (2h - Machine Learning - II)<br/>**22AM302** (2h - Inter-Disciplinary Pro) | III BS(DS), III CS, IV AIML-A, IV AIML-B, IV AIML-D |
| `779` | **Mr Vivek Kumar Saini** | **12h** | 12 | **22CS201** (12h - Database Management Sy) | II AIML-D, II AIML-I |
| `842` | **Ms. Vemuri Lakshmi Ravali** | **8h** | 8 | **22AM205** (8h - Data Engineering Found) | II AIML-A, II AIML-B |
| `816` | **Ms. Ambati Hemalatha** | **6h** | 6 | **22AM204** (6h - Machine Learning) | III DS-B, IV CS |
| `836` | **Ms. P Seetha Lakshmi** | **6h** | 6 | **22CS201** (6h - Database Management Sy) | II AIML-A |
| `459` | **Dr. C. Sateesh Kumar Reddy** | **5h** | 5 | **22CS203** (5h - Object-Oriented Progra) | II BS(DS) |
| `751` | **Dr. P.M. Benson Mansingh** | **3h** | 3 | **22MT506** (3h - Mathematics for Artifi) | I MTECH(DS) |
| `800` | **Mr. Srinivas Rao Pallanti** | **2h** | 2 | **22AM302** (2h - Inter-Disciplinary Pro) | III CSBS |

### 3.4 Teaching Associates & Lab Faculty (34 faculty)

| ID | Faculty Name | Total Hours | Raw Slots | Subjects Taught (Code, Name & Hours) | Sections Handled |
|:---:|---|:---:|:---:|---|---|
| `468` | **Dr. S.Srikantha Reddy** | **30h** | 30 | **22TP202** (25h - Data Structures using )<br/>**22AM804** (5h - Cryptography and Netwo) | II AIML-A, II AIML-C, II AIML-E, II AIML-J, III CS |
| `460` | **Dr. Chennapradaga Amarendra** | **26h** | 26 | **22CS303** (18h - Web Technologies)<br/>**22DS201** (8h - Foundations of Data Sc) | II DS-A, II DS-B, III AIML-A, III AIML-D, III AIML-F |
| `462` | **Dr. Fayaz Ahmad Naikoo** | **25h** | 25 | **22AM204** (8h - Machine Learning)<br/>**22DS201** (2h - Foundations of Data Sc)<br/>**22CS204** (15h - Computer Networks) | I MSC(DS), II CS-A, II CS-B, III BS(DS), III DS-A, III IOT (+1 more) |
| `467` | **Dr. P. Giri Prasad** | **24h** | 24 | **22AM201** (18h - Artificial Intelligenc)<br/>**22CS303** (6h - Web Technologies) | II AIML-C, II AIML-F, II AIML-I, II AIML-J, II AIML-K, II AIML-L (+1 more) |
| `455` | **Dr. A.V. Nageswara Rao** | **23h** | 26 | **22TP202** (4h - Data Structures using )<br/>**22ST203** (13h - Probability Theory and)<br/>**22AM810** (4h - Internet of Things)<br/>**22IT801** (3h - AI Integrated Embedded)<br/>**22AM302** (2h - Inter-Disciplinary Pro) | II AIML-B, II AIML-K, II CSBS, II DS-A, II DS-B, III IOT |
| `463` | **Dr. G. Kalaiarasi** | **22h** | 22 | **22AM201** (18h - Artificial Intelligenc)<br/>**22IT201** (4h - Microprocessor and Mic) | II AIML-B, II AIML-G, II AIML-H, II AIML-I, II AIML-J, II AIML-L (+1 more) |
| `849` | **Mr. T. Krishna** | **22h** | 22 | **22TP302** (22h - Quantitative Aptitude ) | III AIML-A, III AIML-B, III AIML-C, III AIML-D, III AIML-E, III AIML-F (+2 more) |
| `722` | **Dr Gurusamy Murugesan** | **21h** | 21 | **22AM205** (14h - Data Engineering Found)<br/>**22AM402** (4h - Text Mining)<br/>**22AM301** (3h - Deep Learning) | II AIML-H, II AIML-J, II AIML-K, II AIML-L, II MSC(DS), IV AIML-B (+1 more) |
| `457` | **Dr. Arnab De** | **20h** | 23 | **22AM803** (16h - Computer Vision)<br/>**22CS207** (7h - Operating Systems) | II CSBS, III AIML-A, III AIML-B, III AIML-C, III AIML-F, III BS(DS) |
| `739` | **Dr. Fathimabi Shaik** | **19h** | 19 | **22AM402** (19h - Text Mining) | IV AIML-A, IV AIML-B, IV AIML-C, IV AIML-D, IV AIML-E |
| `825` | **Ms. G. Mahalakshmi** | **18h** | 18 | **22CS203** (18h - Object-Oriented Progra) | II AIML-A, II AIML-D, II AIML-G |
| `837` | **Ms. S. RadhaRani** | **18h** | 18 | **22CS201** (18h - Database Management Sy) | II AIML-B, II AIML-E, II AIML-K |
| `441` | **Abdul Rehman** | **17h** | 17 | **22AM811** (15h - Generative AI and Agen)<br/>**22AM204** (2h - Machine Learning) | I MTECH(DS), IV AIML-A, IV AIML-B, IV AIML-C, IV AIML-D, IV AIML-E |
| `797` | **Mr. Sattwik Barua** | **15h** | 15 | **22AM404** (15h - Ethics in Computing an) | IV AIML-A, IV AIML-B, IV AIML-C, IV AIML-D, IV AIML-E |
| `798` | **Mr. Satwik Singh** | **15h** | 15 | **22AM301** (10h - Deep Learning)<br/>**22AM204** (5h - Machine Learning) | III AIML-A, III AIML-B, III AIML-D, III AIML-F, III AIML-G, III DS-A |
| `847` | **Sk Chand Basha** | **15h** | 15 | **22TP302** (15h - Quantitative Aptitude ) | III CS, III CSBS, III DS-A, III DS-B, III IOT |
| `848` | **K. Jnaneswar** | **15h** | 15 | **22AM812** (15h - Machine Learning Opera) | III AIML-B, III AIML-D, III AIML-E, III AIML-G |
| `724` | **Mr Satyajeet Prakash** | **12h** | 12 | **22AM404** (8h - Ethics in Computing an)<br/>**22CS816** (4h - Web and Database Secur) | IV CS, IV CSBS, IV DS |
| `790` | **Mr. K.Sambasivarao** | **12h** | 12 | **22CS303** (12h - Web Technologies) | III DS-A, III DS-B |
| `444` | **Ch.Omkara Lakshmi** | **10h** | 10 | **22TP202** (2h - Data Structures using )<br/>**22CS203** (2h - Object-Oriented Progra)<br/>**22DS201** (2h - Foundations of Data Sc)<br/>**22CS816** (1h - Web and Database Secur)<br/>**22AM811** (3h - Generative AI and Agen) | II CS-A, II DS-A, II DS-B, IV CS, IV DS |
| `443` | **CHANDOLU CHARANA SREE** | **8h** | 8 | **AAI** (8h - Applied Artificial Int) | I BS(DS), I MSC(DS) |
| `474` | **GUNTI VASANTHI** | **8h** | 8 | **22AM205** (8h - Data Engineering Found) | II AIML-H, II AIML-I |
| `764` | **Mr D Vinod Kumar** | **8h** | 8 | **22AM201** (8h - Artificial Intelligenc) | II DS-A, II DS-B |
| `791` | **Mr. N. Murali Krishna** | **8h** | 8 | **22CS203** (8h - Object-Oriented Progra) | II AIML-E, II AIML-J, II CS-A, II CS-B |
| `795` | **Dr Ramesh Kumar Mojjada** | **8h** | 8 | **22CS203** (2h - Object-Oriented Progra)<br/>**22AM401** (6h - Knowledge Representati) | II AIML-L, IV AIML-D, IV AIML-E |
| `844` | **Out Source** | **8h** | 8 | **22CS801** (8h - Advanced Data Structur) | III AIML-A, III AIML-C |
| `840` | **Ms. Ugge Naga Nandini** | **7h** | 7 | **22AM806** (6h - Data Warehousing and D)<br/>**22CS406** (1h - Privacy Preserving and) | III CSBS, IV CS |
| `820` | **Ms. Beulah Bontha** | **6h** | 6 | **22TP202** (6h - Data Structures using ) | II AIML-G, II AIML-H, II AIML-L |
| `454` | **Dr. A Subramanyam** | **4h** | 4 | **22PY201** (4h - Physics for Quantum Co) | II IOT |
| `472` | **GOPI KRISHNA P** | **4h** | 4 | **22SA101** (4h - Physical Fitness, Spor) | I BS(DS), II BS(DS) |
| `802` | **Ms Akhila** | **4h** | 4 | **22CS811** (4h - Cloud Security) | IV CS |
| `442` | **CHALLA SAI MOHITHA** | **3h** | 3 | **22EN104** (3h - Technical English Comm) | I BS(DS) |
| `774` | **Mr Prasant Kumar Sahoo** | **2h** | 2 | **22DS801** (2h - Applied Time Series An) | IV DS |
| `473` | **GUDLURU UMADEVI** | **1h** | 1 | **CAL/AL/P** (1h - Computer Aided Learnin) | IV AIML-D |

