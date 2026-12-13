# Spider dev subset: Qwen2.5-Coder 7B Instruct (Q4_K_M) on Apple M3 Pro, llama.cpp in Docker, 4 CPU threads

200 questions (50 per official hardness level), run 2026-12-13. Temperature 0.

| Stage | Metric | easy | medium | hard | extra | subset | dev-weighted (95 % CI) |
|---|---|---|---|---|---|---|---|
| first | repo | 98.0 | 98.0 | 80.0 | 52.0 | 82.0 | 87.6 (83.5-89.8) |
| first | strict | 98.0 | 96.0 | 80.0 | 50.0 | 81.0 | 86.4 (81.9-89.0) |
| first | official | 98.0 | 98.0 | 80.0 | 50.0 | 81.5 | 87.3 (83.2-89.6) |
| retry | repo | 98.0 | 100.0 | 84.0 | 66.0 | 87.0 | 91.4 (87.8-93.1) |
| retry | strict | 98.0 | 98.0 | 82.0 | 58.0 | 84.0 | 88.9 (84.8-91.1) |
| retry | official | 98.0 | 100.0 | 82.0 | 62.0 | 85.5 | 90.4 (86.8-92.3) |
| repair | repo | 98.0 | 100.0 | 84.0 | 66.0 | 87.0 | 91.4 (87.8-93.1) |
| repair | strict | 98.0 | 98.0 | 82.0 | 58.0 | 84.0 | 88.9 (84.8-91.1) |
| repair | official | 98.0 | 100.0 | 82.0 | 62.0 | 85.5 | 90.4 (86.8-92.3) |

Dev-weighted interval: Jeffreys posterior per level plus the unsampled dev questions (eval/stats.py stratified_bayes).

- Query runs: first 93.5 %, retry 99.0 %, repair 99.0 %.
- Self-correction (first -> retry) fixed 8 questions under the official match, 10 repo, 6 strict; 13 questions needed a retry. A retry only follows a database error, so it cannot break a question.
- Empty-result repair: triggered 14 times (gold also empty in 10); official 0 fixed, 0 broken, repo 0 fixed, 0 broken, strict 0 fixed, 0 broken.
- Gold query returns no rows: 12 questions (flight_2 11, world_1 1), final query passes the official match on 10; dev-weighted official accuracy without them 90.3 %.
- Latency per question: median 10.3 s, p90 37.7 s.
- Repo matcher vs official match on the final queries: repo_only: extra columns 3.

## Failures (final stage, official metric)

**dev 96 (car_1, hard)** What is the model of the car with the smallest amount of horsepower?

```sql
-- gold
SELECT T1.Model FROM CAR_NAMES AS T1 JOIN CARS_DATA AS T2 ON T1.MakeId  =  T2.Id ORDER BY T2.horsepower ASC LIMIT 1;
-- predicted
SELECT Model FROM car_names WHERE MakeId = (SELECT MakeId FROM cars_data ORDER BY Horsepower ASC LIMIT 1)
```
Returned 406 rows [['chevrolet'], ['buick'], ['plymouth']]; gold 1 rows [['amc']]

**dev 104 (car_1, hard)** What are the different models for the cards produced after 1980?

```sql
-- gold
SELECT DISTINCT T1.model FROM MODEL_LIST AS T1 JOIN CAR_NAMES AS T2 ON T1.model  =  T2.model JOIN CARS_DATA AS T3 ON T2.MakeId  =  T3.id WHERE T3.year  >  1980;
-- predicted
SELECT DISTINCT T1.Model 
FROM model_list AS T1 
JOIN car_names AS T2 ON T1.ModelId = T2.ModelId 
JOIN cars_data AS T3 ON T2.MakeId = T3.MakeId 
WHERE T3.Year > 1980
```
Error: no such column: T2.ModelId

**dev 142 (car_1, hard)** What model has the most different versions?

```sql
-- gold
SELECT Model FROM CAR_NAMES GROUP BY Model ORDER BY count(*) DESC LIMIT 1;
-- predicted
SELECT Model FROM model_list GROUP BY Model ORDER BY COUNT(*) DESC LIMIT 1
```
Returned 1 rows [['amc']]; gold 1 rows [['ford']]

**dev 151 (car_1, extra)** Which distinctive models are produced by maker with the full name General Motors or weighing more than 3500?

```sql
-- gold
SELECT DISTINCT T2.Model FROM CAR_NAMES AS T1 JOIN MODEL_LIST AS T2 ON T1.Model  =  T2.Model JOIN CAR_MAKERS AS T3 ON T2.Maker  =  T3.Id JOIN CARS_DATA AS T4 ON T1.MakeId  =  T4.Id WHERE T3.FullName  =  'General Motors' OR T4.weight  >  3500;
-- predicted
SELECT DISTINCT T1.Model
FROM model_list AS T1
JOIN car_names AS T2 ON T1.ModelId = T2.ModelId
JOIN cars_data AS T3 ON T2.MakeId = T3.MakeId
WHERE T2.Make = 'general motors' OR T3.Weight > 3500
```
Error: no such column: T2.ModelId

**dev 175 (car_1, extra)** Which are the car makers which produce at least 2 models and more than 3 car makers ? List the id and the maker .

```sql
-- gold
select t1.id ,  t1.maker from car_makers as t1 join model_list as t2 on t1.id  =  t2.maker group by t1.id having count(*)  >=  2 intersect select t1.id ,  t1.maker from car_makers as t1 join model_list as t2 on t1.id  =  t2.maker join car_names as t3 on t2.model  =  t3.model group by t1.id having count(*)  >  3;
-- predicted
SELECT Maker, FullName
FROM car_makers
WHERE Id IN (
    SELECT Maker
    FROM model_list
    GROUP BY Maker
    HAVING COUNT(Model) >= 2
)
GROUP BY Maker, FullName
HAVING COUNT(Maker) > 3
```
Returned 0 rows []; gold 6 rows [[2, 'volkswagen'], [4, 'gm'], [5, 'ford']]

**dev 176 (car_1, extra)** What are the ids and makers of all car makers that produce at least 2 models and make more than 3 cars?

```sql
-- gold
SELECT T1.Id ,  T1.Maker FROM CAR_MAKERS AS T1 JOIN MODEL_LIST AS T2 ON T1.Id  =  T2.Maker GROUP BY T1.Id HAVING count(*)  >=  2 INTERSECT SELECT T1.Id ,  T1.Maker FROM CAR_MAKERS AS T1 JOIN MODEL_LIST AS T2 ON T1.Id  =  T2.Maker JOIN CAR_NAMES AS T3 ON T2.model  =  T3.model GROUP BY T1.Id HAVING count(*)  >  3;
-- predicted
SELECT Maker, Id
FROM car_makers
WHERE Id IN (
    SELECT Maker
    FROM model_list
    GROUP BY Maker
    HAVING COUNT(Model) >= 2
)
AND Id IN (
    SELECT MakeId
    FROM car_names
    GROUP BY MakeId
    HAVING COUNT(Model) > 3
)
```
Returned 0 rows []; gold 6 rows [[2, 'volkswagen'], [4, 'gm'], [5, 'ford']]

**dev 312 (cre_Doc_Template_Mgt, extra)** Return the id and type code of the template that is used for the greatest number of documents.

```sql
-- gold
SELECT T1.template_id ,  T2.Template_Type_Code FROM Documents AS T1 JOIN Templates AS T2 ON T1.template_id  =  T2.template_id GROUP BY T1.template_id ORDER BY count(*) DESC LIMIT 1
-- predicted
SELECT T.Template_ID, T.Template_Type_Code
FROM Templates T
JOIN Documents D ON T.Template_ID = D.Template_ID
GROUP BY T.Template_ID, T.Template_Type_Code
ORDER BY COUNT(*) DESC
LIMIT 1
```
Returned 1 rows [[11, 'BK']]; gold 1 rows [[25, 'PP']]

**dev 923 (dog_kennels, extra)** Find the id, last name and cell phone of the professionals who live in the state of Indiana or have performed more than two treatments.

```sql
-- gold
SELECT professional_id ,  last_name ,  cell_number FROM Professionals WHERE state  =  'Indiana' UNION SELECT T1.professional_id ,  T1.last_name ,  T1.cell_number FROM Professionals AS T1 JOIN Treatments AS T2 ON T1.professional_id  =  T2.professional_id GROUP BY T1.professional_id HAVING count(*)  >  2
-- predicted
SELECT DISTINCT p.professional_id, p.last_name, p.cell_number
FROM Professionals p
JOIN Treatments t ON p.professional_id = t.professional_id
WHERE p.state = 'Indiana'
UNION
SELECT p.professional_id, p.last_name, p.cell_number
FROM Professionals p
JOIN Treatments t ON p.professional_id = t.professional_id
GROUP BY p.professional_id
HAVING COUNT(t.treatment_id) > 2
```
Returned 2 rows [[8, 'Hyatt', '328.842.3792'], [9, 'Kshlerin', '962-983-8109x3509']]; gold 3 rows [[1, 'Braun', '(275)939-2435x80863'], [8, 'Hyatt', '328.842.3792'], [9, 'Kshlerin', '962-983-8109x3509']]

**dev 945 (dog_kennels, extra)** Which professionals have operated a treatment that costs less than the average? Give me theor first names and last names.

```sql
-- gold
SELECT DISTINCT T1.first_name ,  T1.last_name FROM Professionals AS T1 JOIN Treatments AS T2 WHERE cost_of_treatment  <  ( SELECT avg(cost_of_treatment) FROM Treatments )
-- predicted
SELECT first_name, last_name
FROM Professionals
WHERE professional_id IN (
    SELECT professional_id
    FROM Treatments
    WHERE cost_of_treatment < (
        SELECT AVG(cost_of_treatment)
        FROM Treatments
    )
)
```
Returned 5 rows [['Vernice', 'Tillman'], ['Ruben', "O'Reilly"], ['Karley', 'Hyatt']]; gold 15 rows [['Taryn', 'Braun'], ['Jayson', 'Ullrich'], ['Olaf', 'Watsica']]

**dev 960 (dog_kennels, extra)** List the last name of the owner owning the youngest dog.

```sql
-- gold
SELECT T1.last_name FROM Owners AS T1 JOIN Dogs AS T2 ON T1.owner_id  =  T2.owner_id WHERE T2.age  =  ( SELECT max(age) FROM Dogs )
-- predicted
SELECT o.last_name
FROM Owners o
JOIN Dogs d ON o.owner_id = d.owner_id
ORDER BY d.date_of_birth DESC
LIMIT 1
```
Returned 1 rows [['Mertz']]; gold 3 rows [['Feil'], ['Fisher'], ['Rippin']]

**dev 980 (dog_kennels, extra)** How many owners temporarily do not have any dogs?

```sql
-- gold
SELECT count(*) FROM Owners WHERE owner_id NOT IN ( SELECT owner_id FROM Dogs )
-- predicted
SELECT COUNT(owner_id) 
FROM Owners 
WHERE owner_id NOT IN (SELECT owner_id FROM Dogs WHERE abandoned_yn = '0')
```
Returned 1 rows [[4]]; gold 1 rows [[3]]

**dev 228 (flight_2, extra)** Give the code of the airport with the least flights.

```sql
-- gold
SELECT T1.AirportCode FROM AIRPORTS AS T1 JOIN FLIGHTS AS T2 ON T1.AirportCode  =  T2.DestAirport OR T1.AirportCode  =  T2.SourceAirport GROUP BY T1.AirportCode ORDER BY count(*) LIMIT 1
-- predicted
WITH FlightCounts AS (
  SELECT SourceAirport, COUNT(*) AS FlightCount
  FROM flights
  GROUP BY SourceAirport
)
SELECT SourceAirport
FROM FlightCounts
ORDER BY FlightCount ASC
LIMIT 1
```
Returned 1 rows [[' AID']]; gold 0 rows []

**dev 229 (flight_2, extra)** Which airline has most number of flights?

```sql
-- gold
SELECT T1.Airline FROM AIRLINES AS T1 JOIN FLIGHTS AS T2 ON T1.uid  =  T2.Airline GROUP BY T1.Airline ORDER BY count(*) DESC LIMIT 1
-- predicted
SELECT T1.Airline, T1.Airline, COUNT(*) AS FlightCount
FROM airlines AS T1
JOIN flights AS T2 ON T1.uid = T2.Airline
GROUP BY T1.Airline
ORDER BY FlightCount DESC
LIMIT 1
```
Returned 1 rows [['Virgin America', 'Virgin America', 100]]; gold 1 rows [['Virgin America']]; passes the repo matcher

**dev 231 (flight_2, extra)** Find the abbreviation and country of the airline that has fewest number of flights?

```sql
-- gold
SELECT T1.Abbreviation ,  T1.Country FROM AIRLINES AS T1 JOIN FLIGHTS AS T2 ON T1.uid  =  T2.Airline GROUP BY T1.Airline ORDER BY count(*) LIMIT 1
-- predicted
SELECT T1.Abbreviation, T1.Country
FROM airlines AS T1
JOIN flights AS T2 ON T1.uid = T2.Airline
GROUP BY T1.uid
ORDER BY COUNT(*) ASC
LIMIT 1
```
Returned 1 rows [['UAL', 'USA']]; gold 1 rows [['AirTran', 'USA']]

**dev 66 (pets_1, extra)** What is the first name of every student who has a dog but does not have a cat?

```sql
-- gold
SELECT T1.fname ,  T1.age FROM student AS T1 JOIN has_pet AS T2 ON T1.stuid  =  T2.stuid JOIN pets AS T3 ON T3.petid  =  T2.petid WHERE T3.pettype  =  'dog' AND T1.stuid NOT IN (SELECT T1.stuid FROM student AS T1 JOIN has_pet AS T2 ON T1.stuid  =  T2.stuid JOIN pets AS T3 ON T3.petid  =  T2.petid WHERE T3.pettype  =  'cat')
-- predicted
SELECT DISTINCT s.Fname
FROM Student s
JOIN Has_Pet hp ON s.StuID = hp.StuID
JOIN Pets p ON hp.PetID = p.PetID
WHERE p.PetType = 'dog'
AND s.StuID NOT IN (
  SELECT hp.StuID
  FROM Has_Pet hp
  JOIN Pets p ON hp.PetID = p.PetID
  WHERE p.PetType = 'cat'
)
```
Returned 1 rows [['Tracy']]; gold 2 rows [['Tracy', 19], ['Tracy', 19]]

**dev 549 (student_transcripts_tracking, extra)** Find the last name of the students who currently live in the state of North Carolina but have not registered in any degree program.

```sql
-- gold
SELECT T1.last_name FROM Students AS T1 JOIN Addresses AS T2 ON T1.current_address_id  =  T2.address_id WHERE T2.state_province_county  =  'NorthCarolina' EXCEPT SELECT DISTINCT T3.last_name FROM Students AS T3 JOIN Student_Enrolment AS T4 ON T3.student_id  =  T4.student_id
-- predicted
SELECT s.last_name
FROM Students s
JOIN Addresses a ON s.current_address_id = a.address_id
WHERE a.state_province_county = 'North Carolina'
AND s.student_id NOT IN (SELECT se.student_id FROM Student_Enrolment se)
```
Returned 0 rows []; gold 2 rows [['Gleichner'], ['Weimann']]

**dev 561 (student_transcripts_tracking, extra)** Which address holds the most number of students currently? List the address id and all lines.

```sql
-- gold
SELECT T1.address_id ,  T1.line_1 ,  T1.line_2 FROM Addresses AS T1 JOIN Students AS T2 ON T1.address_id  =  T2.current_address_id GROUP BY T1.address_id ORDER BY count(*) DESC LIMIT 1
-- predicted
SELECT a.address_id, a.line_1, a.line_2, a.line_3
FROM Addresses a
JOIN Students s ON a.address_id = s.current_address_id
GROUP BY a.address_id, a.line_1, a.line_2, a.line_3
ORDER BY COUNT(s.student_id) DESC
LIMIT 1
```
Returned 1 rows [[9, '0643 Muller Vista', 'Suite 383', None]]; gold 1 rows [[9, '0643 Muller Vista', 'Suite 383']]; passes the repo matcher

**dev 572 (student_transcripts_tracking, hard)** What is the maximum number of times that a course shows up in different transcripts and what is that course's enrollment id?

```sql
-- gold
SELECT count(*) ,  student_course_id FROM Transcript_Contents GROUP BY student_course_id ORDER BY count(*) DESC LIMIT 1
-- predicted
SELECT T1.course_id, T1.student_course_id, COUNT(*) AS transcript_count
FROM Student_Enrolment_Courses AS T1
JOIN Transcript_Contents AS T2 ON T1.student_course_id = T2.student_course_id
GROUP BY T1.course_id, T1.student_course_id
ORDER BY transcript_count DESC
LIMIT 1
```
Returned 1 rows [[6, 0, 4]]; gold 1 rows [[4, 0]]; passes the repo matcher

**dev 576 (student_transcripts_tracking, extra)** What is the id of the semester that had both Masters and Bachelors students enrolled?

```sql
-- gold
SELECT DISTINCT T2.semester_id FROM Degree_Programs AS T1 JOIN Student_Enrolment AS T2 ON T1.degree_program_id  =  T2.degree_program_id WHERE degree_summary_name  =  'Master' INTERSECT SELECT DISTINCT T2.semester_id FROM Degree_Programs AS T1 JOIN Student_Enrolment AS T2 ON T1.degree_program_id  =  T2.degree_program_id WHERE degree_summary_name  =  'Bachelor'
-- predicted
SELECT semester_id
FROM Student_Enrolment
WHERE degree_program_id IN (
    SELECT degree_program_id
    FROM Degree_Programs
    WHERE degree_summary_name IN ('Master', 'Bachelor')
)
GROUP BY semester_id
HAVING COUNT(DISTINCT degree_program_id) > 1
```
Returned 3 rows [[2], [13], [15]]; gold 1 rows [[13]]

**dev 636 (tvshow, hard)** What are the countries that are not playing cartoons written by Todd Casey?

```sql
-- gold
SELECT country FROM TV_Channel EXCEPT SELECT T1.country FROM TV_Channel AS T1 JOIN cartoon AS T2 ON T1.id = T2.Channel WHERE T2.written_by  =  'Todd Casey'
-- predicted
SELECT DISTINCT Country
FROM TV_Channel
WHERE id NOT IN (
    SELECT Channel
    FROM Cartoon
    WHERE Written_by = 'Todd Casey'
)
```
Returned 3 rows [['Italy'], ['United Kingdom'], ['Poland']]; gold 1 rows [['Poland']]

**dev 754 (world_1, extra)** What are the countries where either English or Dutch is the official language ?

```sql
-- gold
select t1.name from country as t1 join countrylanguage as t2 on t1.code  =  t2.countrycode where t2.language  =  "english" and isofficial  =  "t" union select t1.name from country as t1 join countrylanguage as t2 on t1.code  =  t2.countrycode where t2.language  =  "dutch" and isofficial  =  "t"
-- predicted
SELECT DISTINCT T1.Name
FROM country AS T1
JOIN countrylanguage AS T2 ON T1.Code = T2.CountryCode
WHERE T2.Language IN ('English', 'Dutch') AND T2.IsOfficial = 'T'
```
Returned 48 rows [['Aruba'], ['Anguilla'], ['Netherlands Antilles']]; gold 0 rows []

**dev 765 (world_1, extra)** Give the mean life expectancy of countries in which English is not the official language.

```sql
-- gold
SELECT avg(LifeExpectancy) FROM country WHERE Name NOT IN (SELECT T1.Name FROM country AS T1 JOIN countrylanguage AS T2 ON T1.Code  =  T2.CountryCode WHERE T2.Language  =  "English" AND T2.IsOfficial  =  "T")
-- predicted
SELECT AVG(T1.LifeExpectancy)
FROM country AS T1
JOIN countrylanguage AS T2 ON T1.Code = T2.CountryCode
WHERE T2.Language = 'English' AND T2.IsOfficial = 'F'
```
Returned 1 rows [[74.95]]; gold 1 rows [[65.48]]

**dev 773 (world_1, hard)** Which countries have greater area than that of any country in Europe?

```sql
-- gold
SELECT Name FROM country WHERE SurfaceArea  >  (SELECT min(SurfaceArea) FROM country WHERE Continent  =  "Europe")
-- predicted
SELECT Name
FROM country
WHERE SurfaceArea > (SELECT MAX(SurfaceArea) FROM country WHERE Continent = 'Europe')
```
Returned 0 rows []; gold 238 rows [['Aruba'], ['Afghanistan'], ['Angola']]

**dev 777 (world_1, extra)** What are the Asian countries which have a population larger than that of any country in Africa?

```sql
-- gold
SELECT Name FROM country WHERE Continent  =  "Asia"  AND population  >  (SELECT min(population) FROM country WHERE Continent  =  "Africa")
-- predicted
SELECT Name
FROM country
WHERE Continent = 'Asia' AND Population > (
    SELECT MAX(Population)
    FROM country
    WHERE Continent = 'Africa'
)
```
Returned 6 rows [['Bangladesh'], ['China'], ['Indonesia']]; gold 51 rows [['Afghanistan'], ['United Arab Emirates'], ['Armenia']]

**dev 785 (world_1, extra)** What are the names of cities in Europe for which English is not the official language?

```sql
-- gold
SELECT DISTINCT T2.Name FROM country AS T1 JOIN city AS T2 ON T2.CountryCode  =  T1.Code WHERE T1.Continent  =  'Europe' AND T1.Name NOT IN (SELECT T3.Name FROM country AS T3 JOIN countrylanguage AS T4 ON T3.Code  =  T4.CountryCode WHERE T4.IsOfficial  =  'T' AND T4.Language  =  'English')
-- predicted
SELECT c.Name
FROM city c
JOIN country co ON c.CountryCode = co.Code
JOIN countrylanguage cl ON co.Code = cl.CountryCode
WHERE co.Continent = 'Europe' AND cl.Language = 'English' AND cl.IsOfficial = 'F'
```
Returned 13 rows [['København'], ['Århus'], ['Odense']]; gold 753 rows [['Amsterdam'], ['Rotterdam'], ['Haag']]

**dev 439 (wta_1, easy)** Find the highest rank of losers in all matches.

```sql
-- gold
SELECT min(loser_rank) FROM matches
-- predicted
SELECT MAX(loser_rank) AS highest_loser_rank FROM matches
```
Returned 1 rows [[112]]; gold 1 rows [[1]]

**dev 459 (wta_1, hard)** Find the first name and country code of the player who did the most number of tours.

```sql
-- gold
SELECT T1.country_code ,  T1.first_name FROM players AS T1 JOIN rankings AS T2 ON T1.player_id  =  T2.player_id ORDER BY T2.tours DESC LIMIT 1
-- predicted
SELECT p.first_name, p.country_code
FROM players p
JOIN rankings r ON p.player_id = r.player_id
GROUP BY p.player_id
ORDER BY SUM(r.tours) DESC
LIMIT 1
```
Returned 1 rows [['Eleni', 'GRE']]; gold 1 rows [['USA', 'Julia']]

**dev 460 (wta_1, hard)** What is the first name and country code of the player with the most tours?

```sql
-- gold
SELECT T1.country_code ,  T1.first_name FROM players AS T1 JOIN rankings AS T2 ON T1.player_id  =  T2.player_id ORDER BY T2.tours DESC LIMIT 1
-- predicted
SELECT p.first_name, p.country_code
FROM players p
JOIN rankings r ON p.player_id = r.player_id
GROUP BY p.player_id
ORDER BY SUM(r.tours) DESC
LIMIT 1
```
Returned 1 rows [['Eleni', 'GRE']]; gold 1 rows [['USA', 'Julia']]

**dev 464 (wta_1, hard)** What is the name of the winner who has won the most matches, and how many rank points does this player have?

```sql
-- gold
SELECT winner_name ,  winner_rank_points FROM matches GROUP BY winner_name ORDER BY count(*) DESC LIMIT 1
-- predicted
SELECT p.first_name, p.last_name, r.ranking_points
FROM players p
JOIN matches m ON p.player_id = m.winner_id
JOIN rankings r ON p.player_id = r.player_id
WHERE r.ranking_date = (SELECT MAX(ranking_date) FROM rankings)
GROUP BY p.player_id
ORDER BY COUNT(m.match_num) DESC
LIMIT 1
```
Returned 1 rows [['Angelique', 'Kerber', 3156]]; gold 1 rows [['Angelique Kerber', 3715]]

