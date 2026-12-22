"""Random but realistic Indian names, mobile numbers and addresses (same seed = same people)."""
import random

MALE = ["Aman", "Vikram", "Harpreet", "Gurpreet", "Rajesh", "Sandeep", "Manish", "Naveen", "Deepak", "Rohan",
        "Karan", "Ankit", "Suresh", "Mohit", "Pankaj", "Jatin", "Sahil", "Arjun", "Kunal", "Tarun", "Amit",
        "Rakesh", "Vivek", "Nitin", "Yash", "Gaurav", "Lokesh", "Sunil", "Ramesh", "Mukesh", "Anil", "Dinesh",
        "Pradeep", "Vinod", "Ashok", "Rahul", "Varun", "Abhishek", "Prashant", "Harish", "Balwinder", "Jaspreet"]
FEMALE = ["Priya", "Simran", "Anjali", "Kavita", "Sunita", "Meena", "Ritu", "Pooja", "Neetu", "Komal", "Harleen",
          "Swati", "Nisha", "Jyoti", "Manpreet", "Divya", "Shweta", "Rekha", "Tanvi", "Isha", "Geeta", "Seema",
          "Poonam", "Anita", "Sapna", "Rani", "Lata", "Mamta", "Kiran", "Payal", "Ruchi", "Sneha", "Nidhi",
          "Aarti", "Bhavna", "Deepika", "Kajal", "Preeti", "Sarita", "Varsha"]
SURNAMES = ["Sharma", "Verma", "Singh", "Gill", "Malik", "Chauhan", "Bansal", "Kapoor", "Sethi", "Arora",
            "Dhillon", "Saini", "Rana", "Khanna", "Mittal", "Bhatia", "Walia", "Tuteja", "Goyal", "Sandhu",
            "Gupta", "Yadav", "Joshi", "Mehta", "Nair", "Reddy", "Patel", "Kaur", "Thakur", "Pandey",
            "Mishra", "Tiwari", "Bose", "Das", "Iyer", "Menon", "Jain", "Agarwal", "Chopra", "Bajwa"]
BLOOD = ["A+", "B+", "O+", "AB+", "O-", "B-", "A-", "AB-"]
BLOOD_W = [22, 30, 32, 8, 2, 3, 2, 1]


class People:
    def __init__(self, seed):
        self.rng = random.Random(seed)
        self.names, self.phones = set(), set()

    def name(self, gender):
        pool = MALE if gender == "Male" else FEMALE
        for _ in range(500):
            n = f"{self.rng.choice(pool)} {self.rng.choice(SURNAMES)}"
            if n not in self.names:
                self.names.add(n)
                return n
        return f"{self.rng.choice(pool)} {self.rng.choice(SURNAMES)}"

    def phone(self):
        """10-digit Indian mobile: starts 6-9, no run of 4 equal / sequential digits, not a repeated pattern."""
        r = self.rng
        while True:
            first = r.choices([9, 8, 7, 6], [45, 25, 22, 8])[0]
            digits = [first] + [r.randint(0, 9) for _ in range(9)]
            if first == 6 and digits[1] < 3:
                continue
            s = "".join(map(str, digits))
            if s in self.phones or not _looks_real(s):
                continue
            self.phones.add(s)
            return s

    def blood_group(self):
        return self.rng.choices(BLOOD, BLOOD_W)[0]


def _looks_real(s):
    for i in range(len(s) - 3):
        w = s[i:i + 4]
        if len(set(w)) == 1:
            return False
        d = [int(c) for c in w]
        if all(d[j + 1] - d[j] == 1 for j in range(3)) or all(d[j] - d[j + 1] == 1 for j in range(3)):
            return False
    if s[:5] == s[5:] or len(set(s)) < 5:
        return False
    if s.endswith("0000") or s[-3:] in ("000", "999"):
        return False
    return True