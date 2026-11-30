# Lookahead allocation — do GPUs ki misaal

GPU share ko 1,000 milli mein naapte hain. GPU 1 par A ke paas 500 aur B ke paas 200 hain. GPU 2 par doosre kaam ne 800 liye huay hain. Ab 500, 600 aur 300 milli ki teen requests aati hain. Pehli do high priority hain aur 300 wali low priority hai. Har request ko apna poora share aik device par chahiye.

| Waqt / event | GPU 1 free | GPU 2 free | Kya ho sakta hai |
|---|---:|---:|---|
| t=0 | 300 | 200 | Total 500 free hain, magar 500 wali request dono mein se kisi par fit nahi hoti. 300 wali GPU 1 par fit hoti hai. |
| t=1, koi release nahi | 300 | 200 | Sirf waqt guzarnay se capacity release nahi hoti. |
| t=2, A complete, agar 300 ko roka tha | 800 | 200 | 500 wali ko GPU 1 par dene ke baad 300 free bachenge. |
| t=3, B bhi complete | 500 | 200 | High 600 abhi bhi fit nahi hoti. Do GPUs ki free capacity ko jor kar is request ko nahi de sakte. |
| Jab 500 wali complete ho | 1,000 | 200 | Ab 600 aur 300 wali GPU 1 par saath fit ho sakti hain. |

**300 ko abhi dene ka doosra rasta.** Agar 300 ko t=0 par de dein aur woh t=2 par bhi chal rahi ho, A ke jaane se bilkul 500 free hongay. Pehli high request phir bhi fit ho jati hai. Sirf is pehli request ki bunyaad par 300 ko rokne ka faida nahi. Magar agar pehli eligible high request 600 ki ho, A ke release par usay 800 ki jagah 500 hi milte. Tab low request ko rokna higher-priority request ka start jaldi kar sakta hai. Har reservation utilization aur waiting ke darmiyan aik trade-off hai.

**Implementation.** LOOKAHEAD har feasible low-priority placement par us device ke running tasks ki predicted remaining duration dekhta hai. Remaining estimate = max(0, LightGBM ki predicted lifecycle duration − already served time). Running tasks ko expected release ke order mein dekh kar free share update karta hai. Agar horizon ke andar aik higher-priority waiting request fit hone wali hai aur proposed backfill us fit ko rok dega, to us device par allocation defer karta hai. Kisi aur feasible device ko phir bhi choose kar sakta hai. Aik hi waqt par resources tab release hotay hain jab simulator completion event deta hai.

    Har feasible task/device pair ke liye:
        current free share aur waiting priority dekho
        is device ke predicted releases ko earliest se latest dekho
        low task ke estimated finish aur lookahead horizon tak:
            release ke baad high task ka fit check karo
            agar backfill high task ko block kare to pair ko defer karo
        baqi pairs mein QoS, ready order aur best fit se dispatch karo
    aglay event par actual capacity ke saath dobara faisla karo

**Technical had.** Ye local heuristic single-device future fit check karta hai. Ye poori queue ki global future assignment optimize nahi karta. Agar A ka estimate ghalat ho, capacity haqiqat mein free honay tak reallocation nahi hoti. Overdue prediction ko zero remaining maana jata hai, is liye reservation zyada dair tak bhi reh sakti hai. Aging ke baad purani requests high queue mein aa sakti hain. Missing deadlines ki wajah se ye hard real-time guarantee nahi deta. Alibaba gpu_milli compute share hai. Contiguous VRAM addresses ka fragmentation is trace se measure nahi hota.

**Experiment.** Configuration mein exactly same hardware aur offset rakh kar PRIORITY aur LOOKAHEAD compare karo. Waiting, blocked share metric, utilization, starvation aur completions saath dekho. Mukhtalif offsets aur lookahead horizons par change repeat karke report karo. DQN alag learned policy hai aur uske decisions bhi isi resource checker se guzarte hain.
