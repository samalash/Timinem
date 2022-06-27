const { SlashCommandBuilder } = require('@discordjs/builders');
const { queue } = require('../queueMap.js');
const { MessageEmbed, MessageActionRow, MessageButton } = require('discord.js');

module.exports = {
	data: new SlashCommandBuilder()
		.setName('queue')
		.setDescription('Displays the song queue.'),
	async execute(interaction) {
        function serverQueue() { return queue.get(interaction.guildId); }
        const memberVoiceChannel = interaction.member.voice.channel;
        var pages;
        
        
        if (!serverQueue()){
            await interaction.reply({content:':x: I must be in a voice channel to use this command.', ephemeral:false});
        }else if((memberVoiceChannel && (serverQueue().voiceChannel.id != memberVoiceChannel.id)) || !memberVoiceChannel){
            await interaction.reply({content:':x: You must be in my voice channel to use this command.', ephemeral:false});
        }else if(serverQueue().songs.length < 1){
                await interaction.reply({content:":x: There's nothing in queue.", ephemeral:false});
    
    
        }else{
            // ACCESS QUEUE SONGS
            const songs = serverQueue().songs;
            console.log(serverQueue().songs.length);


            // FUNCTION TO SET THE CURRENT TOTAL NUMBER OF PAGES IN QUEUE, TO ACTIVATE EVERY TIME BUTTON PRESSED
            function setNumPages() {
                if (serverQueue().songs.length <= 11){
                    pages = 1;
                }else if (serverQueue().songs.length % 10 <= 1){
                    pages = Math.floor(serverQueue().songs.length/10);
                }else{
                    pages = Math.floor(serverQueue().songs.length/10) + 1;
                }
            }
            setNumPages();

            // CREATING SOME VARIABLES
            var curPage = 1;
            const user = interaction.user;
            const userIcon = user.avatarURL();
            const serverIcon = interaction.guild.iconURL();

            // CREATE EMBED WITH QUEUE IN IT
            function makeEmbed(){
                const queueEmbed = new MessageEmbed()
                .setColor('#0099ff')
                .setTitle('Song Queue')
                .setAuthor({ name: interaction.guild.name, iconURL: serverIcon })
                
                .addFields(
                    { name: '\u200B', value: '\u200B' },
                    { name: 'Now playing:', value: "[" + serverQueue().songs[0].title + "](" + serverQueue().songs[0].url + "), requested by " + serverQueue().songs[0].member.displayName + "(" + serverQueue().songs[0].member.displayName + ")" },
                )
                
                for (i = 1+(10*(curPage-1)); i <= 10*curPage; i++){
                    if(serverQueue().songs[i]){
                        queueEmbed.addField('\u200B', i + ": [" + serverQueue().songs[i].title + "](" + serverQueue().songs[i].url + "), requested by " + serverQueue().songs[i].member.displayName + "(" + serverQueue().songs[i].member.displayName + ")");
                    }else{
                        break;
                    }
                    
                }
                queueEmbed.setTimestamp()
                queueEmbed.setFooter({ text: 'Page ' + curPage + '/' + pages + ' | Loop Mode: ' + serverQueue().loop, iconURL: userIcon});
                return queueEmbed;
            }

            // CREATE ROW WITH NEXT AND PREVIOUS PAGE BUTTONS IN IT
            var row;
            function makeButtons(prevDis, nextDis) {
                let newRow = new MessageActionRow()
                .addComponents(
                    new MessageButton()
                        .setCustomId('prev')
                        .setLabel('<')
                        .setStyle('PRIMARY')
                        .setDisabled(prevDis),
                    new MessageButton()
                        .setCustomId('next')
                        .setLabel('>')
                        .setStyle('PRIMARY')
                        .setDisabled(nextDis),
    
                );
                return newRow;
            }

            // IF MULTIPLE PAGES, CREATE BUTTONS AND CHECK FOR CLICKS
            if (pages > 1){
                row = new MessageActionRow()
                .addComponents(
                    new MessageButton()
                        .setCustomId('prev')
                        .setLabel('<')
                        .setStyle('PRIMARY')
                        .setDisabled(true),
                    new MessageButton()
                        .setCustomId('next')
                        .setLabel('>')
                        .setStyle('PRIMARY'),
    
                );
                await interaction.reply({ embeds: [makeEmbed()], components: [makeButtons(true, false)], });
                var iReply;
                interaction.fetchReply()
                    .then(reply => iReply=reply)
                    .catch(console.error);

                // ON BUTTON PRESS, CHANGE PAGES. STOP DETECTING CLICKS AFTER "time" MILLISECONDS
                const filter = i => (i.customId === 'next' || i.customId === 'prev') && i.user.id === user.id;
                const collector = interaction.channel.createMessageComponentCollector({ filter, time: 600000 });
                /*
                interaction.fetchReply()
                    .then(reply => console.log(`Replied with ${reply.id}`))
                    .catch(console.error);
                */
                
                collector.on('collect', async i => {
                    if (!i.isButton()) return;
                    if (i.user.id != user.id) return;
                    if (i.message.id != iReply.id) return;
                    
                    i.deferUpdate();

                    setNumPages();
                    if (i.customId === 'next'){
                        curPage++;
                        if (curPage>pages){
                            curPage = pages;
                        }

                        var nextDisabled = false;
                        if (curPage == pages){
                            nextDisabled = true;
                        }
                        row = new MessageActionRow()
                            .addComponents(
                                new MessageButton()
                                    .setCustomId('prev')
                                    .setLabel('<')
                                    .setStyle('PRIMARY')
                                    .setDisabled(false),
                                new MessageButton()
                                    .setCustomId('next')
                                    .setLabel('>')
                                    .setStyle('PRIMARY')
                                    .setDisabled(nextDisabled),
                            );

                        var lowEnd = 10 * (curPage - 1) + 1;
                        var highEnd = 10 * curPage;
                        
                        

                        interaction.editReply({ embeds: [makeEmbed()], components: [makeButtons(false, nextDisabled)], });
                    }

                    if (i.customId === 'prev'){
                        curPage--;
                        var prevDisabled = false;
                        if (curPage == 1){
                            prevDisabled = true;
                        }
                        row = new MessageActionRow()
                            .addComponents(
                                new MessageButton()
                                    .setCustomId('prev')
                                    .setLabel('<')
                                    .setStyle('PRIMARY')
                                    .setDisabled(prevDisabled),
                                new MessageButton()
                                    .setCustomId('next')
                                    .setLabel('>')
                                    .setStyle('PRIMARY')
                                    .setDisabled(false),
                            );

                        var lowEnd = 10 * (curPage - 1) + 1;
                        var highEnd = 10 * curPage;
                        
                        

                        interaction.editReply({ embeds: [makeEmbed()], components: [makeButtons(prevDisabled, false)], });
                    }

                });
                
                // AFTER "time" ENDS, DISABLE BUTTONS
                collector.on('end', collected => {
                    interaction.editReply({ embeds: [makeEmbed()], components: [makeButtons(true, true)], });
                });

            }else{
                // IF ONE QUEUE PAGE, DON'T MAKE BUTTONS
                await interaction.reply({ embeds: [makeEmbed()] });
            }

            

            
            
        }
            
        
        
		
	},
};