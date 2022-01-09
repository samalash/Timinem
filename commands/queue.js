const { SlashCommandBuilder } = require('@discordjs/builders');
const { queue } = require('../queueMap.js');
const { MessageEmbed } = require('discord.js');


module.exports = {
	data: new SlashCommandBuilder()
		.setName('queue')
		.setDescription('Displays the song queue.'),
	async execute(interaction) {
        function serverQueue() { return queue.get(interaction.guildId); }
        const memberVoiceChannel = interaction.member.voice.channel;

        

        if (!serverQueue()){
            await interaction.reply({content:':x: I must be in a voice channel to use this command.', ephemeral:false});
        }else if((memberVoiceChannel && (serverQueue().voiceChannel.id != memberVoiceChannel.id)) || !memberVoiceChannel){
            await interaction.reply({content:':x: You must be in my voice channel to use this command.', ephemeral:false});
        }else if(serverQueue().songs.length < 1){
                await interaction.reply({content:":x: There's nothing in queue.", ephemeral:false});
    
    
        }else{
            const songs = serverQueue().songs;
            if (serverQueue().songs.length % 10 > 1 || serverQueue().songs.length < 10){
                const pages = 1 + Math.floor(serverQueue().songs.length/10);
            }else{
                const pages = Math.floor(serverQueue().songs.length/10);
            }
            const curPage = 1;
            const userIcon = interaction.user.avatarURL();
            const serverIcon = interaction.guild.iconURL();

            function makeEmbed(){
                const queueEmbed = new MessageEmbed()
                .setColor('#0099ff')
                .setTitle('Song Queue')
                .setAuthor({ name: interaction.guild.name, iconURL: serverIcon })
                
                .addFields(
                    { name: '\u200B', value: '\u200B' },
                    { name: 'Now playing:', value: "[" + serverQueue().songs[0].title + "](" + serverQueue().songs[0].url + "), requested by " + serverQueue().songs[0].member.name },
                    { name: '\u200B', value: '\u200B' },
                )
                
                for (i = 1+(10*(curPage-1)); i <= 10; i++){
                    if(serverQueue().songs[i]){
                        queueEmbed.addField('\u200B', i + ": [" + serverQueue().songs[i].title + "](" + serverQueue().songs[i].url + "), requested by " + serverQueue().songs[i].member.name);
                    }else{
                        break;
                    }
                    
                }
                queueEmbed.setTimestamp()
                queueEmbed.setFooter({ text: 'Page ' + curPage + '/' + pages + '| Loop Mode: ' + serverQueue().loop});
                return queueEmbed;
            }
            interaction.reply({ embeds: [makeEmbed()] });
        }
            
        
        
		
	},
};