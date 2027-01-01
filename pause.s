; pause: wait 1/5 second. The Wait command of the Amiga knows only whole seconds.
; The program is in winuae.py as PAUSE. It was put into machine code by hand.
        movem.l a6,-(sp)
        move.l  4.w,a6
        lea     dosname(pc),a1
        moveq   #0,d0
        jsr     -552(a6)        ; OpenLibrary
        tst.l   d0
        beq.s   .out
        move.l  d0,a6
        moveq   #10,d1          ; 10 of 1/50 second
        jsr     -198(a6)        ; Delay
        move.l  a6,a1
        move.l  4.w,a6
        jsr     -414(a6)        ; CloseLibrary
.out    moveq   #0,d0
        movem.l (sp)+,a6
        rts
dosname dc.b    "dos.library",0
