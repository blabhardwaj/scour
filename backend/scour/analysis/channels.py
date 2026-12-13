import re

BOARDS = {"linkedin": "LinkedIn", "naukri": "Naukri", "indeed": "Indeed", "glassdoor": "Glassdoor",
          "foundit": "foundit", "monster": "foundit", "ziprecruiter": "ZipRecruiter", "instahyre": "Instahyre",
          "iimjobs": "iimjobs", "hirist": "hirist", "wellfound": "Wellfound", "angellist": "Wellfound",
          "shine": "Shine", "timesjobs": "TimesJobs", "dice": "Dice", "built in": "Built In", "builtin": "Built In",
          "simplyhired": "SimplyHired", "cutshort": "Cutshort", "apna": "apna",
          "efinancialcareers": "eFinancialCareers", "careerbuilder": "CareerBuilder", "jobleads": "JobLeads",
          "bebee": "BeBee", "jobrapido": "Jobrapido", "handshake": "Handshake", "internshala": "Internshala",
          "smartrecruiters job search": "SmartRecruiters", "talents by vaia": "Vaia", "jooble": "Jooble",
          "talent.com": "Talent.com", "myinternships": "MyInternships", "teal": "Teal", "adzuna": "Adzuna"}
COMPANY_SITE = "Company site"
OTHER = "Other sites"
CAREER_WORDS = re.compile(r"\b(?:careers?|jobs at|job portal|recruiting|talent)\b", re.I)


def squash(text):
    return re.sub(r"[^a-z0-9]+", "", (text or "").casefold())


def channel_of(posting):
    if posting.source != "Google Jobs":
        return COMPANY_SITE
    via = " ".join((posting.via or "").split())
    folded = via.casefold()
    for marker, name in BOARDS.items():
        if re.search(rf"(?<![a-z]){re.escape(marker)}(?![a-z])", folded):
            return name
    company = squash(posting.company)
    if CAREER_WORDS.search(via) or (company and company[:6] in squash(via)):
        return COMPANY_SITE
    return OTHER
