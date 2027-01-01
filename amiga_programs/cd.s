; cd: go to another drawer. In Kickstart 1.3 this is not a part of the Shell, but a command on the Workbench disk.
; The scripts put it in C on a hard disk image or floppy image. From Kickstart 2.0 the Shell uses its own.
; The program is in workbench.py as CD. It was put into machine code by hand.
        movem.l d2-d3/a6,-(sp)
        clr.b   -1(a0,d0.l)     ; the line end behind the name
        cmpi.b  #'"',(a0)
        bne.s   .plain
        addq.l  #1,a0           ; a name between quotes: without them
        move.l  a0,a1
.next   move.b  (a1)+,d0
        beq.s   .plain
        cmpi.b  #'"',d0
        bne.s   .next
        clr.b   -1(a1)
.plain  move.l  a0,d2
        move.l  4.w,a6
        lea     dosname(pc),a1
        moveq   #0,d0
        jsr     -552(a6)        ; OpenLibrary
        moveq   #20,d3          ; the answer when something is wrong
        tst.l   d0
        beq.s   .out
        move.l  d0,a6
        move.l  d2,d1
        moveq   #-2,d2          ; to read
        jsr     -84(a6)         ; Lock
        move.l  d0,d1
        beq.s   .close
        moveq   #0,d3
        jsr     -126(a6)        ; CurrentDir
        move.l  d0,d1
        beq.s   .close
        jsr     -90(a6)         ; UnLock the old one
.close  move.l  a6,a1
        move.l  4.w,a6
        jsr     -414(a6)        ; CloseLibrary
.out    move.l  d3,d0
        movem.l (sp)+,d2-d3/a6
        rts
dosname dc.b    "dos.library",0
