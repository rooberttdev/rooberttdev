"""Render profile statistics from the GitHub API, without third-party image services."""
import html
import json
import os
import pathlib
import subprocess
from collections import Counter
from datetime import date

LOGIN = os.environ.get("GITHUB_REPOSITORY_OWNER", "rooberttdev")
OUT = pathlib.Path("dist-stats")
NAVY, PANEL, BORDER = "#0B1628", "#14263B", "#34506B"
WHITE, MUTED, ORANGE = "#F1F5F9", "#B1C7DE", "#FF9900"

def api(query, **variables):
    args = ["gh", "api", "graphql", "-f", "query=" + query]
    for key, val in variables.items():
        if val is not None:
            args.extend(["-f", f"{key}={val}"])
    result = json.loads(subprocess.check_output(args, text=True))
    if result.get("errors"):
        raise RuntimeError(result["errors"])
    return result["data"]["user"]

def load_data():
    profile = api("""query($login:String!) {
      user(login:$login) {
        contributionsCollection {
          totalPullRequestContributions
          totalPullRequestReviewContributions
          totalIssueContributions
          contributionCalendar {
            totalContributions
            weeks { contributionDays { date contributionCount } }
          }
        }
      }
    }""", login=LOGIN)
    repos_query = """query($login:String!, $cursor:String) {
      user(login:$login) {
        repositories(first:50, after:$cursor, privacy:PUBLIC, ownerAffiliations:OWNER, isFork:false) {
          pageInfo { hasNextPage endCursor }
          nodes {
            name stargazerCount
            languages(first:20, orderBy:{field:SIZE,direction:DESC}) {
              totalSize edges { size node { name color } }
            }
          }
        }
      }
    }"""
    repos, cursor = [], None
    while True:
        page = api(repos_query, login=LOGIN, cursor=cursor)["repositories"]
        repos.extend(page["nodes"])
        if not page["pageInfo"]["hasNextPage"]:
            break
        cursor = page["pageInfo"]["endCursor"]
    return profile["contributionsCollection"], repos

def text(x, y, val, size=14, color=MUTED, weight=400, anchor="start"):
    return f'<text x="{x}" y="{y}" font-size="{size}" font-weight="{weight}" fill="{color}" text-anchor="{anchor}">{html.escape(str(val))}</text>'

def rect(x, y, w, h, fill, rx=0, stroke=None):
    st = f' stroke="{stroke}"' if stroke else ""
    return f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{rx}" fill="{fill}"{st}/>'

def svg(name, w, h, title, items):
    content = "".join(items)
    OUT.mkdir(exist_ok=True)
    (OUT / name).write_text(
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}" font-family="Arial,Helvetica,sans-serif" role="img"><title>{html.escape(title)}</title>'
        + rect(.5,.5,w-1,h-1,NAVY,12,BORDER) + content + '</svg>', encoding="utf-8")

def render_summary(coll, repos):
    cal = coll["contributionCalendar"]
    values = [
        ("Contributions", f'{cal["totalContributions"]:,}'),
        ("Public repositories*", str(len(repos))),
        ("Stars received*", str(sum(r["stargazerCount"] for r in repos))),
        ("Pull requests", str(coll["totalPullRequestContributions"])),
        ("Code reviews", str(coll["totalPullRequestReviewContributions"])),
        ("Issues opened", str(coll["totalIssueContributions"])),
    ]
    p = [text(22,30,"GitHub overview",17,WHITE,700),text(418,30,"LAST 12 MONTHS",10,ORANGE,700,"end")]
    for i,(label,value) in enumerate(values):
        x=22+(i%2)*207; y=48+(i//2)*56
        p += [rect(x,y,190,48,PANEL,7), text(x+10,y+17,label,11), text(x+10,y+38,value,20,WHITE,700)]
    p += [text(22,235,"* Public, non-fork repositories; stars and repo count are all-time.",10)]
    svg("github-summary.svg",440,250,"GitHub overview",p)

def render_languages(repos):
    totals, colors = Counter(), {}
    overall=0
    for repo in repos:
        if repo["name"] == LOGIN:
            continue
        lang = repo.get("languages") or {}
        overall += lang.get("totalSize",0)
        for edge in lang.get("edges",[]):
            name = edge["node"]["name"]
            totals[name] += edge["size"]
            colors[name] = edge["node"].get("color") or "#8395A7"
    top=totals.most_common(5)
    other=max(0,overall-sum(v for _,v in top))
    if other: top.append(("Other",other))
    colors["Other"]="#8294A8"
    p=[text(22,30,"Languages",17,WHITE,700),text(418,30,"PUBLIC CODE",10,ORANGE,700,"end")]
    if not overall:
        p += [text(22,80,"No language data available.",14)]
    else:
        x=22
        for lang,value in top:
            width=396*value/overall
            p += [rect(round(x,2),45,round(width,2),9,colors[lang],0)]
            x+=width
        for i,(lang,value) in enumerate(top):
            y=77+i*25
            p += [rect(22,y-10,10,10,colors[lang],2),text(40,y,lang,13,WHITE,500),text(418,y,f"{value/overall:.1%}",13,MUTED,500,"end")]
    p += [text(22,235,"By code bytes across public non-fork repositories.",10)]
    svg("github-languages.svg",440,250,"Languages in public repositories",p)

def render_activity(coll):
    weeks=coll["contributionCalendar"]["weeks"]
    vals=[sum(d["contributionCount"] for d in w["contributionDays"]) for w in weeks]
    max_y=max(1,max(vals or [0]))
    p=[text(24,31,"Contribution activity",18,WHITE,700),text(936,31,"LAST 12 MONTHS",11,ORANGE,700,"end")]
    x0,y0,plot_width,plot_height=48,48,888,151
    for i in range(4):
        y=y0+plot_height*(1-i/3)
        p += [rect(x0,y,plot_width,1,BORDER),text(x0-8,y+4,round(max_y*i/3),10,MUTED,400,"end")]
    slot=plot_width/max(1,len(vals)); bw=max(2,slot-3)
    last_month=None
    for i,(week,value) in enumerate(zip(weeks,vals)):
        x=x0+i*slot
        h=plot_height*value/max_y
        if value>0:
            p += [rect(round(x+1,2),round(y0+plot_height-h,2),round(bw,2),round(h,2),ORANGE,2)]
        if week["contributionDays"]:
            d=date.fromisoformat(week["contributionDays"][0]["date"])
            if d.month != last_month:
                p += [text(x+1,220,d.strftime("%b"),10)]
                last_month=d.month
    p += [text(24,245,"Weekly totals from the GitHub contribution calendar.",11)]
    svg("github-activity.svg",960,260,"Weekly contribution activity",p)

def main():
    coll,repos=load_data()
    render_summary(coll,repos)
    render_languages(repos)
    render_activity(coll)

if __name__ == "__main__":
    main()
